import { getJson, patchJson, postForm, postJson, putJson } from "./api.js";

const bookingsPath = "/api/bookings";

function bookingPath(bookingId) {
  return `${bookingsPath}/${encodeURIComponent(bookingId)}`;
}

export function getProviderAvailability({ providerId, date, excludeBookingId }, signal) {
  const params = new URLSearchParams({ date });
  if (excludeBookingId) params.set("exclude_booking_id", excludeBookingId);
  return getJson(`/api/providers/${encodeURIComponent(providerId)}/availability?${params}`, {
    authenticated: true, signal,
  });
}

export function getProviderDailySchedule(date, signal) {
  const params = new URLSearchParams({ date });
  return getJson(`/api/booking-requests/schedule?${params}`, { authenticated: true, signal });
}

export function setSlotAvailability(date, slotNumber, isAvailable) {
  return putJson("/api/booking-requests/schedule/slots", {
    appointment_date: date, slot_number: slotNumber, is_available: isAvailable,
  }, { authenticated: true });
}

export function getBookingQuote(serviceIds, slots, date, signal) {
  const body = { service_ids: serviceIds, appointment_date: date };
  if (slots.length) body.slot_numbers = slots;
  return postJson(`${bookingsPath}/quote`, body, { authenticated: true, signal });
}

export function createCustomerBooking(payload, idempotencyKey) {
  return postJson(bookingsPath, payload, {
    authenticated: true, headers: { "Idempotency-Key": idempotencyKey },
  });
}

export function uploadCustomerBookingAttachments(bookingId, serviceId, files) {
  const body = new FormData();
  body.append("service_id", serviceId);
  files.forEach((file) => body.append("files", file));
  return postForm(`${bookingPath(bookingId)}/attachments`, body, { authenticated: true });
}

export function getCustomerBookingDetails(bookingId, signal) {
  return getJson(bookingPath(bookingId), { authenticated: true, signal });
}

export function updateCustomerBooking(bookingId, changes) {
  return patchJson(bookingPath(bookingId), changes, { authenticated: true });
}

export function getCustomerBookings(signal) {
  return getJson("/api/customers/me/bookings", { authenticated: true, signal });
}
