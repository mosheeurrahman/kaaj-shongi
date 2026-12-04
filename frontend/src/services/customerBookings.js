function bookingPath(bookingId) {
  return `/api/bookings/${encodeURIComponent(bookingId)}`;
}

export async function getCustomerBookings(request, customerId, signal) {
  const data = await request("/api/customers/me/bookings", { signal, cache: "no-store" });
  if (data?.customer_id !== customerId || !Array.isArray(data.bookings)) {
    throw new Error("The booking history response could not be read.");
  }
  return data.bookings;
}

export async function getCustomerBooking(request, bookingId, customerId, signal) {
  const detail = await request(bookingPath(bookingId), { signal, cache: "no-store" });
  if (detail?.booking?.booking_id !== bookingId || detail.booking.customer_id !== customerId ||
      !Array.isArray(detail.services) || !Array.isArray(detail.status_history)) {
    throw new Error("The booking details response could not be read.");
  }
  return detail;
}

export async function updateCustomerBooking(request, bookingId, changes, signal) {
  const result = await request(bookingPath(bookingId), { method: "PATCH", body: changes, signal });
  if (result?.booking_id !== bookingId || typeof result.message !== "string") {
    throw new Error("The booking update response could not be read.");
  }
  return result;
}
