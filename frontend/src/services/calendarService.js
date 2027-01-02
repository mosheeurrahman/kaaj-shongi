import { getJson, postJson } from "./api.js";

export function fetchCalendarStatus(signal) {
  return getJson("/api/calendar/status", { authenticated: true, signal });
}

export function fetchGoogleConnectUrl() {
  return getJson("/api/calendar/google/connect-url", { authenticated: true });
}

export function disconnectGoogleCalendar() {
  return postJson("/api/calendar/google/disconnect", {}, { authenticated: true });
}

// -- calendar: Builds query string (month, include_past) and fetches appointments
export function fetchPersonalAppointments({ month, includePast = false, signal } = {}) {
  const params = new URLSearchParams();
  if (month) params.set("month", month);
  if (includePast) params.set("include_past", "true");
  const qs = params.toString();
  return getJson(`/api/calendar/appointments${qs ? `?${qs}` : ""}`, {
    authenticated: true,
    signal,
  });
}

export function syncBookingToGoogleCalendar(bookingId) {
  return postJson(`/api/calendar/sync/${encodeURIComponent(bookingId)}`, {}, { authenticated: true });
}

export function syncAllAcceptedBookings() {
  return postJson("/api/calendar/sync-all", {}, { authenticated: true });
}
