import { getBlob, getJson, postJson } from "./api.js";

function invoiceEndpoint(invoiceId) {
  return `/api/invoices/${encodeURIComponent(invoiceId)}`;
}

export async function findCustomerInvoiceForBooking(bookingId, signal) {
  const query = new URLSearchParams({ booking_id: bookingId, limit: 1 });
  const result = await getJson(`/api/invoices?${query}`, { authenticated: true, signal });
  if (result.items.length === 0) return null;
  return result.items[0];
}

export function getCustomerInvoice(invoiceId, signal) {
  return getJson(invoiceEndpoint(invoiceId), { authenticated: true, signal });
}

export function getCustomerInvoicePdf(invoiceId, signal) {
  return getBlob(`${invoiceEndpoint(invoiceId)}/pdf`, { authenticated: true, signal });
}

export function resendCustomerInvoice(invoiceId, signal) {
  return postJson(`${invoiceEndpoint(invoiceId)}/resend`, undefined, { authenticated: true, signal });
}
