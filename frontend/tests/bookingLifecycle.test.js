import assert from "node:assert/strict";
import { test } from "node:test";
import { watchBookingProgress } from "../src/services/bookingProgressConnection.js";
import { isBookingAccessError, isScheduleBehind, matchingBookingProgress } from "../src/utils/bookingAccess.js";
import { getCheckoutReturnLocation, getSubscriptionReturnLocation } from "../src/routes/bookingPaths.js";
import { canSubmitBookingDispute } from "../src/utils/customerBookingDisputes.js";
import { disputeResolutionLabel, partialRefundPoisha, settlementOptions } from "../src/utils/adminDisputes.js";
import { formatPaymentAmount } from "../src/utils/bookingFormatting.js";

test("sign-in only restores a recognized checkout return on a customer booking", () => {
  const bookingPath = "/customer/bookings/09432f95-4f80-4377-95cc-2773aaa86eba";
  assert.deepEqual(getCheckoutReturnLocation({ pathname: bookingPath, search: "?checkout=returned" }), {
    pathname: bookingPath, search: "?checkout=returned",
  });
  assert.deepEqual(getCheckoutReturnLocation({ pathname: bookingPath, search: "?checkout=cancelled&extra=1" }), {
    pathname: bookingPath, search: "?checkout=cancelled",
  });
  assert.equal(getCheckoutReturnLocation({ pathname: bookingPath, search: "?checkout=paid" }), null);
  assert.equal(getCheckoutReturnLocation({ pathname: "//example.com/customer/bookings/123", search: "?checkout=returned" }), null);
  assert.equal(getCheckoutReturnLocation({ pathname: "/provider/bookings/123", search: "?checkout=returned" }), null);
});

test("provider sign-in restores only verified subscription return paths and strips unrelated parameters", () => {
  const pathname = "/provider/verification";
  for (const result of ["returned", "cancelled"]) {
    const search = `?checkout=${result}`;
    assert.deepEqual(getSubscriptionReturnLocation({ pathname, search: search + "&extra=1" }), { pathname, search });
    assert.equal(getCheckoutReturnLocation({ pathname, search }), null);
  }
  assert.equal(getSubscriptionReturnLocation({ pathname, search: "?checkout=paid" }), null);
  for (const other of ["/customer/bookings/123", "/provider/profile", "//example.org/provider/verification"]) {
    assert.equal(getSubscriptionReturnLocation({ pathname: other, search: "?checkout=returned" }), null);
  }
});

test("checkout amounts keep both poisha digits", () => {
  assert.equal(formatPaymentAmount(0), "৳0.00");
  assert.equal(formatPaymentAmount(1), "৳0.01");
  assert.equal(formatPaymentAmount(11505), "৳115.05");
  assert.equal(formatPaymentAmount(undefined), "Not available");
});

function progressFixture(t) {
  t.mock.timers.enable({ apis: ["setTimeout", "setInterval"] });
  const originalWindow = globalThis.window;
  const originalDocument = globalThis.document;
  globalThis.window = globalThis;
  globalThis.document = { visibilityState: "visible" };
  const bookingId = "my-booking";
  const snapshot = { booking_id: bookingId, status: "accepted" };
  const sockets = [];
  const state = {};
  let currentToken = "original-token";
  let accessError;
  const readSnapshotRequest = t.mock.fn(async () => {
    if (accessError) throw accessError;
    return snapshot;
  });
  const connection = watchBookingProgress({
    bookingId,
    readSnapshotRequest,
    openSocket() {
      const socket = {
        send: t.mock.fn(),
        close: t.mock.fn(),
        receive(data) {
          this.onmessage?.({ data: JSON.stringify(data) });
        },
      };
      sockets.push(socket);
      return socket;
    },
    readToken: () => currentToken,
    onProgress: (update) => Object.assign(state, update),
  });
  t.after(() => {
    connection.stop();
    globalThis.window = originalWindow;
    globalThis.document = originalDocument;
  });
  return {
    state, snapshot, sockets, connection, readSnapshotRequest,
    setToken: (token) => { currentToken = token; },
    deny: (status) => { accessError = Object.assign(new Error("Access denied"), { status }); },
  };
}

test("a replaced token reconnects after the original socket is rejected", async (t) => {
  const { sockets, snapshot, state, connection, setToken } = progressFixture(t);
  sockets[0].onopen();
  assert.deepEqual(JSON.parse(sockets[0].send.mock.calls[0].arguments[0]), {
    type: "authenticate", access_token: "original-token",
  });
  sockets[0].onclose({ code: 1008 });
  await connection.refresh();
  t.mock.timers.tick(1000);
  assert.equal(sockets.length, 1);

  setToken("renewed-token");
  await connection.refresh();
  t.mock.timers.tick(1000);
  assert.equal(sockets.length, 2);
  sockets[1].onopen();
  assert.equal(JSON.parse(sockets[1].send.mock.calls[0].arguments[0]).access_token, "renewed-token");
  sockets[1].receive({ type: "booking_progress", data: snapshot });
  assert.equal(state.online, true);
});

test("heartbeats keep a healthy stream open and the idle watchdog recovers a stalled stream", async (t) => {
  const { sockets, snapshot, state, connection, readSnapshotRequest } = progressFixture(t);
  await connection.refresh();
  sockets[0].receive({ type: "booking_progress", data: snapshot });
  t.mock.timers.tick(9000);
  sockets[0].receive({ type: "heartbeat" });
  t.mock.timers.tick(9000);
  assert.equal(sockets[0].close.mock.callCount(), 0);
  t.mock.timers.tick(3000);
  assert.equal(sockets[0].close.mock.callCount(), 1);
  assert.equal(state.online, false);
  await connection.refresh();
  assert.ok(readSnapshotRequest.mock.callCount() >= 2);
  t.mock.timers.tick(1000);
  assert.equal(sockets.length, 2);
});

test("confirmed authorization failures discard a previously loaded snapshot and stop retries", async (t) => {
  for (const status of [401, 403, 404]) {
    await t.test(String(status), async (subtest) => {
      const { sockets, state, connection, deny } = progressFixture(subtest);
      await connection.refresh();
      assert.ok(state.data);
      deny(status);
      sockets[0].onclose({ code: 1008 });
      await connection.refresh();
      assert.equal(state.data, null);
      assert.equal(state.error.status, status);
      subtest.mock.timers.tick(60000);
      assert.equal(sockets.length, 1);
    });
  }
  assert.equal(isBookingAccessError({ status: 500 }), false);
});

test("detail pricing is shown with the matching schedule revision only", () => {
  const original = { schedule_history: [] };
  const rescheduled = { schedule_history: [{}] };
  const next = { schedule_revision: 1, status: "pending" };
  assert.equal(isScheduleBehind(original, next), true);
  assert.equal(matchingBookingProgress(original, next), null);
  assert.equal(isScheduleBehind(rescheduled, next), false);
  assert.equal(matchingBookingProgress(rescheduled, next), next);
  assert.equal(matchingBookingProgress(rescheduled, { schedule_revision: 0 }), null);
});

test("complaints require an unrestricted booking awaiting verification", () => {
  const state = { status: "awaiting_otp", dispute_active: false };
  assert.equal(canSubmitBookingDispute(state.status, state, []), true);
  assert.equal(canSubmitBookingDispute("completed", state, []), false);
  assert.equal(canSubmitBookingDispute(state.status, { ...state, dispute_active: true }, []), false);
  for (const status of ["awaiting_provider_response", "pending", "under_review", "refund_pending"]) {
    assert.equal(canSubmitBookingDispute(state.status, state, [{ status }]), false);
  }
});

test("historical decisions remain readable and excluded from settlement options", () => {
  assert.equal(disputeResolutionLabel("rework_required"), "Require Additional Work");
  assert.deepEqual(Object.keys(settlementOptions), ["no_refund", "partial_refund", "full_refund"]);
});

test("partial refunds respect the provider net and stay below the full payment", () => {
  const dispute = { partial_limit_poisha: 1005, total_amount_poisha: 1200 };
  assert.equal(partialRefundPoisha("10.05", dispute), 1005);
  assert.equal(partialRefundPoisha("0.1", dispute), 10);
  for (const amount of ["", "0", "-1", "0.001", "1e1", "10.06", "12"]) {
    assert.equal(partialRefundPoisha(amount, dispute), null);
  }
  assert.equal(partialRefundPoisha("12", { ...dispute, partial_limit_poisha: 1200 }), null);
});
