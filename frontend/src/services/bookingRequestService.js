import { apiWebSocketUrl, getJson, patchJson, postForm, postJson } from "./api.js";

const basePath = "/api/booking-requests";
const bookingIdPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

export const BOOKING_PAGE_SIZE = 10;
export const SERVICE_LIFECYCLE = ["pending", "accepted", "on_the_way", "in_progress", "awaiting_otp", "completed"];
export const BOOKING_STATUSES = [...SERVICE_LIFECYCLE, "declined", "cancelled"];

export function isBookingId(bookingId) {
  return typeof bookingId === "string" && bookingIdPattern.test(bookingId);
}

function bookingPath(bookingId) {
  return `${basePath}/${encodeURIComponent(bookingId)}`;
}

export function getBookingSummary(signal) {
  return getJson(`${basePath}/summary`, { authenticated: true, signal });
}

export function getProviderBookingRequests({ status, page }, signal) {
  const query = new URLSearchParams();
  if (status !== "all") query.set("status", status);
  query.set("page", page);
  query.set("limit", BOOKING_PAGE_SIZE);

  return getJson(`${basePath}/requests?${query}`, { authenticated: true, signal });
}

export function getBookingDetails(bookingId, signal) {
  return getJson(bookingPath(bookingId), { authenticated: true, signal });
}

export function getBookingProgress(bookingId, signal) {
  return getJson(`${bookingPath(bookingId)}/progress`, { authenticated: true, signal });
}

export function updateBookingProgress(bookingId, status) {
  return patchJson(`${bookingPath(bookingId)}/progress`, { status }, { authenticated: true });
}

export async function getBookingCompletion(bookingId, signal) {
  const state = await getJson(`${bookingPath(bookingId)}/completion`, { authenticated: true, signal });
  return { ...state, receivedAt: Date.now() };
}

export function resendBookingOtp(bookingId) {
  return postJson(`${bookingPath(bookingId)}/completion/resend`, undefined, { authenticated: true });
}

export function verifyBookingOtp(bookingId, otp) {
  return postJson(`${bookingPath(bookingId)}/completion/verify`, { otp }, { authenticated: true });
}

export function getBookingDisputes(bookingId, signal) {
  return getJson(`${bookingPath(bookingId)}/disputes`, { authenticated: true, signal });
}

export function submitBookingDispute(bookingId, description) {
  return postJson(`${bookingPath(bookingId)}/disputes`, { description }, { authenticated: true });
}

export function uploadBookingDisputeImages(bookingId, disputeId, files) {
  const body = new FormData();
  files.forEach((file) => body.append("files", file));
  return postForm(`${bookingPath(bookingId)}/disputes/${encodeURIComponent(disputeId)}/attachments`, body, { authenticated: true });
}

export function getBookingProgressStreamUrl(bookingId) {
  return apiWebSocketUrl(`${bookingPath(bookingId)}/progress/stream`);
}

export function getActiveProviderBookings(page, signal) {
  const query = new URLSearchParams({ page, limit: BOOKING_PAGE_SIZE });
  return getJson(`${basePath}/active?${query}`, { authenticated: true, signal });
}

export function getCustomerBookingNotifications(signal) {
  return getJson(`${basePath}/notifications`, { authenticated: true, signal });
}

export function acceptBooking(bookingId) {
  return patchJson(`${bookingPath(bookingId)}/accept`, undefined, { authenticated: true });
}

export function declineBooking(bookingId, reason) {
  return patchJson(`${bookingPath(bookingId)}/decline`, { reason }, { authenticated: true });
}

export function getCancellationEligibility(bookingId, signal) {
  return getJson(`${bookingPath(bookingId)}/cancellation-eligibility`, { authenticated: true, signal });
}

export function cancelBooking(bookingId, reason) {
  return patchJson(`${bookingPath(bookingId)}/cancel`, { reason }, { authenticated: true });
}

export function getBookingHistory(bookingId, signal) {
  return getJson(`${bookingPath(bookingId)}/history`, { authenticated: true, signal });
}

export function getBookingAttachments(bookingId, signal) {
  return getJson(`/api/bookings/${encodeURIComponent(bookingId)}/attachments`, {
    authenticated: true,
    signal,
  });
}
