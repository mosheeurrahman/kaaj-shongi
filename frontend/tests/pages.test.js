import assert from "node:assert/strict";
import test from "node:test";
import { pageAfterSignIn, pageFor } from "../src/utils/pages.js";

test("signed-out users can open login and signup but only see the landing on private URLs", () => {
  assert.deepEqual(pageFor("/login"), { name: "login" });
  assert.deepEqual(pageFor("/signup"), { name: "signup" });
  for (const path of ["/", "/search", "/bookings/123", "/dashboard", "/account/services"]) {
    assert.deepEqual(pageFor(path), { name: "landing" });
  }
});

test("customer routes include search and details and exclude provider management", () => {
  assert.deepEqual(pageFor("/search", "customer"), { name: "search" });
  assert.deepEqual(pageFor("/services/example", "customer"), { name: "service", id: "example" });
  assert.deepEqual(pageFor("/providers/example", "customer"), { name: "provider", id: "example" });
  assert.deepEqual(pageFor("/book/example", "customer"), { name: "booking", id: "example" });
  assert.deepEqual(pageFor("/bookings/example", "customer"), { name: "bookingDetails", id: "example" });
  assert.deepEqual(pageFor("/account/services", "customer"), { name: "home" });
});

test("provider management routes exclude the customer marketplace and booking history", () => {
  assert.deepEqual(pageFor("/account/profile", "provider"), { name: "profile" });
  assert.deepEqual(pageFor("/account/services", "provider"), { name: "inventory" });
  assert.deepEqual(pageFor("/account/portfolio", "provider"), { name: "portfolio" });
  assert.deepEqual(pageFor("/account/booking-requests", "provider"), { name: "requests" });
  for (const path of ["/", "/search", "/services/example", "/bookings", "/book/example"]) {
    assert.deepEqual(pageFor(path, "provider"), { name: "dashboard" });
  }
});

test("sign-in restores only a same-site, role-appropriate path and preserves query parameters", () => {
  assert.equal(pageAfterSignIn("/search?category_id=cat-1", "customer"), "/search?category_id=cat-1");
  assert.equal(pageAfterSignIn("/account/portfolio?service_id=one", "provider"), "/account/portfolio?service_id=one");
  assert.equal(pageAfterSignIn("/account/portfolio", "customer"), "/");
  assert.equal(pageAfterSignIn("/bookings/example", "provider"), "/dashboard");
  assert.equal(pageAfterSignIn("//elsewhere.example/search", "customer"), "/");
  assert.equal(pageAfterSignIn("https://elsewhere.example/search", "customer"), "/");
});
