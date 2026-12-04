import assert from "node:assert/strict";
import test from "node:test";
import { ApiError } from "../src/services/api.js";
import { createBookingSubmission } from "../src/services/bookingSubmission.js";

function fixtures() {
  return {
    draft: {
      appointment_at: "2026-12-06T08:00:00.000Z",
      service_address: "Fixture address",
      services: [{ service_id: "service", problem_description: "Fixture problem" }],
    },
    quote: {
      quote_token: "fixture-quote-a",
      expires_at: "2026-12-05T10:10:00Z",
      provider_id: "provider",
      services: [{ service_id: "service", service_name: "Fixture service", agreed_price: "20.00" }],
      subtotal: "20.00",
      platform_fee: "1.00",
      tax_amount: "2.00",
      total_amount: "23.00",
    },
    booking: {
      message: "Booking created successfully",
      booking_id: "fixture-booking",
      provider_id: "provider",
      status: "pending",
      services: [{ service_id: "service", service_name: "Fixture service", agreed_price: 20 }],
      subtotal: 20,
      platform_fee: 1,
      tax_amount: 2,
      total_amount: 23,
    },
  };
}

function setup(request) {
  const changes = [];
  const requests = [];
  const keys = [];
  let now = Date.parse("2026-12-05T10:01:00Z");
  const submission = createBookingSubmission({
    request(path, options) {
      requests.push({ path, ...options });
      return request(requests.length);
    },
    onChange: (state) => changes.push(state),
    generateKey() {
      const key = `fixture-key-${keys.length + 1}`;
      keys.push(key);
      return key;
    },
    now: () => now,
  });
  return {
    requests, keys, submission,
    current: () => changes.at(-1),
    moveTo: (time) => { now = Date.parse(time); },
  };
}

test("an unknown network outcome retries the exact body and key, even after expiry", async () => {
  const { draft, quote, booking } = fixtures();
  const { requests, keys, submission, current, moveTo } = setup((number) => {
    if (number === 1) throw new TypeError("Failed to fetch");
    return booking;
  });

  await submission.confirm(draft, quote, "provider");
  assert.equal(current().status, "uncertain");
  assert.equal(submission.reset(), false);
  const original = JSON.stringify(requests[0].body);
  assert.deepEqual(requests[0], {
    path: "/api/bookings", method: "POST", headers: { "Idempotency-Key": "fixture-key-1" },
    body: { ...draft, quote_token: quote.quote_token },
  });

  draft.service_address = "Not part of the pending attempt";
  draft.services[0].problem_description = "Edited";
  quote.quote_token = "Edited quote";
  moveTo("2026-12-05T10:15:00Z");
  await submission.retry();

  assert.equal(JSON.stringify(requests[1].body), original);
  assert.equal(requests[1].body, requests[0].body);
  assert.deepEqual(requests[1].headers, requests[0].headers);
  assert.equal(keys.length, 1);
  assert.deepEqual(current(), { status: "success", booking });
});

test("a stale quote stops the attempt and a fresh quote uses a new key after reconfirmation", async () => {
  const { draft, quote, booking } = fixtures();
  const { requests, keys, submission, current } = setup((number) => {
    if (number === 1) throw new ApiError("Booking quote is stale", 409, "Booking quote is stale");
    return booking;
  });
  await submission.confirm(draft, quote, "provider");
  assert.equal(current().status, "requote");
  await submission.retry();
  assert.equal(requests.length, 1);
  assert.equal(submission.reset(), true);
  await submission.confirm(draft, { ...quote, quote_token: "fixture-quote-b" }, "provider");
  assert.deepEqual(keys, ["fixture-key-1", "fixture-key-2"]);
  assert.equal(requests[1].body.quote_token, "fixture-quote-b");
  assert.equal(current().status, "success");
});

test("an expired unsent quote generates neither an attempt nor a request", async () => {
  const { draft, quote } = fixtures();
  const { requests, keys, submission, current, moveTo } = setup(() => assert.fail("Unexpected booking request"));
  moveTo(quote.expires_at);
  await submission.confirm(draft, quote, "provider");
  assert.equal(current().status, "requote");
  assert.deepEqual(keys, []);
  assert.deepEqual(requests, []);
});

test("an uncertain retry can resolve to server expiry, allowing a fresh quote", async () => {
  const { draft, quote } = fixtures();
  const { requests, submission, current, moveTo } = setup((number) => {
    if (number === 1) throw new TypeError("Failed to fetch");
    throw new ApiError("Booking quote expired", 409, "Booking quote expired");
  });
  await submission.confirm(draft, quote, "provider");
  moveTo("2026-12-05T10:20:00Z");
  await submission.retry();
  assert.equal(requests[0].body, requests[1].body);
  assert.equal(current().status, "requote");
  assert.equal(submission.reset(), true);
});

test("double-clicks while submitting and attempts after success cannot create duplicates", async () => {
  const { draft, quote, booking } = fixtures();
  let respond;
  const response = new Promise((resolve) => { respond = resolve; });
  const { requests, keys, submission, current } = setup(() => response);
  const pending = submission.confirm(draft, quote, "provider");
  assert.equal(current().status, "submitting");
  assert.equal(submission.confirm(draft, quote, "provider"), undefined);
  assert.equal(submission.retry(), undefined);
  respond(booking);
  await pending;
  assert.deepEqual(current(), { status: "success", booking });
  assert.equal(submission.confirm(draft, quote, "provider"), undefined);
  assert.equal(submission.retry(), undefined);
  assert.equal(submission.reset(), false);
  assert.equal(requests.length, 1);
  assert.equal(keys.length, 1);
});

test("an authentication failure during recovery retains the unresolved attempt", async () => {
  const { draft, quote, booking } = fixtures();
  const { requests, submission, current } = setup((number) => {
    if (number === 1) throw new TypeError("Failed to fetch");
    if (number === 2) throw new ApiError("Authentication required.", 401);
    return booking;
  });
  await submission.confirm(draft, quote, "provider");
  await submission.retry();
  assert.equal(current().status, "uncertain");
  assert.equal(current().message, "Authentication required.");
  assert.equal(submission.reset(), false);
  await submission.retry();
  assert.equal(current().status, "success");
  assert.ok(requests.every((request) => request.body === requests[0].body &&
    request.headers["Idempotency-Key"] === requests[0].headers["Idempotency-Key"]));
});

test("a key mismatch conflict blocks another submission in the same review", async () => {
  const { draft, quote } = fixtures();
  const detail = "Idempotency key was already used for a different request";
  const { requests, submission, current } = setup(() => { throw new ApiError(detail, 409, detail); });
  await submission.confirm(draft, quote, "provider");
  assert.equal(current().status, "conflict");
  assert.equal(submission.reset(), false);
  await submission.retry();
  assert.equal(requests.length, 1);
});
