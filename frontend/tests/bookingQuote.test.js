import assert from "node:assert/strict";
import test from "node:test";
import { isBookingQuoteExpired, isBookingQuoteResponse, matchesBookingQuote } from "../src/utils/bookingQuote.js";

const quote = {
  quote_token: "fixture-quote",
  expires_at: "2026-12-05T10:10:00Z",
  provider_id: "provider",
  services: [
    { service_id: "first", service_name: "First service", agreed_price: "20.05" },
    { service_id: "second", service_name: "Second service", agreed_price: "30.10" },
  ],
  subtotal: "50.15",
  platform_fee: "2.51",
  tax_amount: "5.02",
  total_amount: "57.68",
};

test("a quote matches the exact provider and unordered service selection", () => {
  assert.equal(matchesBookingQuote(quote, "provider", ["second", "first"]), true);
  assert.equal(matchesBookingQuote(quote, "other-provider", ["first", "second"]), false);
  assert.equal(matchesBookingQuote(quote, "provider", ["first"]), false);
  assert.equal(matchesBookingQuote(quote, "provider", ["first", "third"]), false);
  assert.equal(matchesBookingQuote(quote, "provider", ["first", "first"]), false);
});

test("requires the server's string amounts, expiry, and quote token", () => {
  const valid = (value) => isBookingQuoteResponse(value, "provider", ["first", "second"]);
  assert.equal(valid(quote), true);
  assert.equal(valid({ ...quote, total_amount: 57.68 }), false);
  assert.equal(valid({ ...quote, expires_at: "invalid" }), false);
  assert.equal(valid({ ...quote, quote_token: "" }), false);
  assert.equal(valid({ ...quote, services: [quote.services[0], null] }), false);
});

test("expires exactly at the server deadline and treats an invalid deadline as expired", () => {
  const deadline = Date.parse(quote.expires_at);
  assert.equal(isBookingQuoteExpired(quote.expires_at, deadline - 1), false);
  assert.equal(isBookingQuoteExpired(quote.expires_at, deadline), true);
  assert.equal(isBookingQuoteExpired(quote.expires_at, deadline + 1), true);
  assert.equal(isBookingQuoteExpired("invalid", deadline - 1), true);
});
