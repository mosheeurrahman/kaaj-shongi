import { getJson, postJson } from "./api.js";

function paymentPath(bookingId) {
  return `/api/payments/bookings/${encodeURIComponent(bookingId)}`;
}

export function getCheckoutSummary(bookingId, signal) {
  return getJson(`${paymentPath(bookingId)}/summary`, { authenticated: true, signal });
}

export function startCheckout(bookingId) {
  return postJson(`${paymentPath(bookingId)}/checkout-session`, undefined, { authenticated: true });
}

export function cancelCheckout(bookingId, sessionId) {
  return postJson(`${paymentPath(bookingId)}/checkout-session/cancel`, {
    checkout_session_id: sessionId,
  }, { authenticated: true });
}

export function checkCheckoutStatus(bookingId) {
  return postJson(`${paymentPath(bookingId)}/checkout-session/check`, undefined, { authenticated: true });
}

export function listPaymentTransactions(page, limit, signal) {
  const query = new URLSearchParams({ page, limit });
  return getJson(`/api/payments/transactions?${query}`, { authenticated: true, signal });
}

export async function getBookingRefundRequests(bookingId, signal) {
  const path = `${paymentPath(bookingId)}/refund-requests`;
  const requests = [];
  let page = 1;
  // A booking normally has one request. Include older decisions when a customer reapplies.
  while (true) {
    const query = new URLSearchParams({ page, limit: 100 });
    const result = await getJson(`${path}?${query}`, { authenticated: true, signal });
    for (const request of result.items) requests.push(request);
    if (!result.has_more) return requests;
    page += 1;
  }
}

export function requestBookingRefund(bookingId, reason) {
  return postJson(`${paymentPath(bookingId)}/refund-requests`, { reason }, { authenticated: true });
}
