import { isBookingQuoteExpired, isBookingQuoteResponse } from "../utils/bookingQuote.js";
import { formRequestErrors } from "../utils/formRequestErrors.js";

export const EMPTY_BOOKING_SUBMISSION = { status: "idle" };

function createAttempt(draft, quote, key) {
  const services = draft.services.map(({ service_id, problem_description }) => (
    Object.freeze({ service_id, problem_description })
  ));
  const body = Object.freeze({
    appointment_at: draft.appointment_at,
    service_address: draft.service_address,
    services: Object.freeze(services),
    quote_token: quote.quote_token,
  });
  return Object.freeze({ key, body, providerId: quote.provider_id, expiresAt: quote.expires_at });
}

function isBookingResponse(booking, attempt) {
  return typeof booking?.booking_id === "string" && Boolean(booking.booking_id) &&
    booking.provider_id === attempt.providerId &&
    typeof booking.message === "string" && typeof booking.status === "string" &&
    Array.isArray(booking.services) && booking.services.length === attempt.body.services.length &&
    attempt.body.services.every(({ service_id }) => booking.services.some((item) => (
      item?.service_id === service_id && typeof item.service_name === "string" && Number.isFinite(item.agreed_price)
    ))) &&
    ["subtotal", "platform_fee", "tax_amount", "total_amount"].every((field) => Number.isFinite(booking[field]));
}

function requiresNewQuote(error) {
  return (error?.status === 409 && [
    "Booking quote expired",
    "Booking quote is stale",
    "One or more services were not found or are inactive",
  ].includes(error.detail)) ||
    (error?.status === 403 && error.detail === "Booking quote belongs to another customer or session") ||
    (error?.status === 422 && ["Invalid booking quote", "Booking services do not match the quote"].includes(error.detail));
}

export function createBookingSubmission({
  request, onChange, generateKey = () => globalThis.crypto.randomUUID(), now = Date.now,
}) {
  let state = EMPTY_BOOKING_SUBMISSION;

  function update(next) {
    state = next;
    onChange(next);
  }

  async function send(attempt) {
    const recovering = state.status === "uncertain";
    update({ status: "submitting", attempt });
    try {
      const booking = await request("/api/bookings", {
        method: "POST",
        headers: { "Idempotency-Key": attempt.key },
        body: attempt.body,
      });
      if (!isBookingResponse(booking, attempt)) throw new Error("The booking response could not be verified.");
      update({ status: "success", booking });
    } catch (error) {
      const message = formRequestErrors(error).message;
      if (requiresNewQuote(error)) {
        update({ status: "requote", message });
      } else if (error?.status === 409 && error.detail === "Idempotency key was already used for a different request") {
        update({ status: "conflict", attempt, message });
      } else if (recovering || !Number.isInteger(error?.status) || error.status < 400 ||
          error.status >= 500 || error.status === 401 || error.status === 408) {
        update({ status: "uncertain", attempt, message });
      } else {
        update({ status: "error", attempt, message });
      }
    }
  }

  function confirm(draft, quote, providerId) {
    if (state.status !== "idle") return;
    const serviceIds = draft.services.map(({ service_id }) => service_id);
    if (!isBookingQuoteResponse(quote, providerId, serviceIds) || isBookingQuoteExpired(quote.expires_at, now())) {
      update({ status: "requote", message: "Request a fresh quote for these services." });
      return;
    }
    let key;
    try {
      key = generateKey();
    } catch {
      update({ status: "error", message: "A booking key could not be generated. Open KaajShongi over HTTPS or localhost." });
      return;
    }
    return send(createAttempt(draft, quote, key));
  }

  function retry() {
    // An uncertain request may have succeeded. The server checks for its saved result before expiry.
    if (state.status === "uncertain") return send(state.attempt);
    if (state.status !== "error" || !state.attempt) return;
    if (isBookingQuoteExpired(state.attempt.expiresAt, now())) {
      update({ status: "requote", message: "This quote has expired. Request a new quote to continue." });
      return;
    }
    return send(state.attempt);
  }

  function reset() {
    if (["submitting", "uncertain", "success", "conflict"].includes(state.status)) return false;
    update(EMPTY_BOOKING_SUBMISSION);
    return true;
  }

  return { confirm, retry, reset };
}
