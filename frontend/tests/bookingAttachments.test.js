import assert from "node:assert/strict";
import test from "node:test";
import { apiRequest } from "../src/services/api.js";
import {
  getProblemImages, uploadProblemImages, validateProblemImages,
} from "../src/services/bookingAttachments.js";

const file = (name, type, contents = "fixture image") => new File([contents], name, { type });
const jpeg = file("first.jpg", "image/jpeg");
const png = file("second.png", "image/png");
const webp = file("third.webp", "image/webp");

test("validates file count, MIME type, and the inclusive 5 MiB limit", () => {
  const max = 5 * 1024 * 1024;
  assert.equal(validateProblemImages([jpeg, png, webp, jpeg, png]), "");
  assert.equal(validateProblemImages([file("max.png", "image/png", new Uint8Array(max))]), "");
  assert.match(validateProblemImages([]), /1 to 5/);
  assert.match(validateProblemImages([jpeg, png, webp, jpeg, png, jpeg]), /1 to 5/);
  assert.match(validateProblemImages([file("wrong.gif", "image/gif")]), /JPEG, PNG, or WebP/);
  assert.match(validateProblemImages([file("empty.png", "image/png", "")]), /nonempty/);
  assert.match(validateProblemImages([file("large.png", "image/png", new Uint8Array(max + 1))]), /5 MiB/);
});

test("sends each service separately with repeated file parts and a browser-generated boundary", async (t) => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  t.after(() => { globalThis.fetch = originalFetch; });
  globalThis.fetch = async (url, options) => {
    assert.equal(options.headers.has("Content-Type"), false);
    const request = new Request(url, options);
    const body = await request.formData();
    const files = body.getAll("files");
    calls.push({ service: body.get("service_id"), files: files.map(({ name }) => name) });
    assert.equal(new URL(url).pathname, "/api/bookings/booking/attachments");
    assert.equal(request.headers.get("Authorization"), "Bearer fixture-access");
    assert.match(request.headers.get("Content-Type"), /^multipart\/form-data; boundary=/);
    return Response.json({
      message: "Problem images uploaded successfully",
      booking_id: "booking",
      service_id: body.get("service_id"),
      attachment_paths: files.map((_, index) => `fixture-${index}`),
    });
  };

  const request = (path, options) => apiRequest(path, { ...options, accessToken: "fixture-access" });
  assert.equal(await uploadProblemImages(request, "booking", "service-a", [jpeg, png]), "Problem images uploaded successfully");
  await uploadProblemImages(request, "booking", "service-b", [webp]);
  assert.deepEqual(calls, [
    { service: "service-a", files: ["first.jpg", "second.png"] },
    { service: "service-b", files: ["third.webp"] },
  ]);
});

test("a failed upload can retry the same service and files without making a booking request", async () => {
  const calls = [];
  async function request(path, options) {
    calls.push({
      path,
      service: options.body.get("service_id"),
      files: options.body.getAll("files"),
    });
    if (calls.length === 1) throw new Error("Problem image upload failed");
    return {
      message: "Problem images uploaded successfully",
      booking_id: "booking",
      service_id: "service",
      attachment_paths: ["fixture"],
    };
  }
  await assert.rejects(uploadProblemImages(request, "booking", "service", [jpeg]), /upload failed/);
  await uploadProblemImages(request, "booking", "service", [jpeg]);
  assert.equal(calls.length, 2);
  assert.ok(calls.every(({ path, service, files }) =>
    path === "/api/bookings/booking/attachments" && service === "service" && files[0] === jpeg
  ));
});

test("retrieval returns only server-signed URLs and uses the new links when refreshed", async () => {
  const urls = ["https://storage.example.test/private/image?token=first", "https://storage.example.test/private/image?token=renewed"];
  let requestTime = 1_000;
  let count = 0;
  const signal = new AbortController().signal;
  async function request(path, options) {
    assert.equal(path, "/api/bookings/booking/attachments?service_id=service");
    assert.deepEqual(options, { signal, cache: "no-store" });
    return {
      booking_id: "booking", service_id: "service", expires_in: 60,
      attachments: [{ attachment_path: "internal/path", signed_url: urls[count++] }],
    };
  }

  assert.deepEqual(await getProblemImages(request, "booking", "service", signal, () => requestTime),
    { urls: [urls[0]], expiresAt: 61_000 });
  requestTime = 62_000;
  assert.deepEqual(await getProblemImages(request, "booking", "service", signal, () => requestTime),
    { urls: [urls[1]], expiresAt: 122_000 });
});

test("rejects a mismatched attachment or unsafe signed URL", async () => {
  const response = {
    booking_id: "booking", service_id: "other-service", expires_in: 60,
    attachments: [{ attachment_path: "fixture", signed_url: "https://storage.example.test/image" }],
  };
  await assert.rejects(getProblemImages(() => response, "booking", "service"), /could not be read/);
  response.service_id = "service";
  response.attachments[0].signed_url = "javascript:alert(1)";
  await assert.rejects(getProblemImages(() => response, "booking", "service"), /could not be read/);
});
