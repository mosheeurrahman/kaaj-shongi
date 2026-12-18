import { useCallback, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { useAuth } from "../../hooks/useAuth.js";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { getActiveProviderBookings } from "../../services/bookingRequestService.js";
import BookingRequestError from "./BookingRequestError.jsx";
import BookingSlotDisplay from "./BookingSlotDisplay.jsx";
import BookingStatus from "./BookingStatus.jsx";
import ProviderProgressActions from "./ProviderProgressActions.jsx";
import "./BookingLifecycle.css";

export default function ProviderActiveBookings() {
  const [page, setPage] = useState(1);
  const heading = useRef(null);
  const { accessToken } = useAuth();
  const [accessFailure, setAccessFailure] = useState(null);
  const accessError = accessFailure?.accessToken === accessToken ? accessFailure?.error : null;
  const load = useCallback((signal) => getActiveProviderBookings(page, signal), [page]);
  const { data, error, isLoading, retry } = useBookingRequest(
    accessError ? null : load, { keepData: true, refreshIntervalMs: 10000, refreshKey: accessToken },
  );
  const lastPage = data ? Math.max(1, data.total_pages) : page;

  if (page > lastPage) setPage(lastPage);

  return (
    <section className="booking-lifecycle" aria-labelledby="provider-active-bookings">
      <div className="booking-lifecycle__heading">
        <h2 id="provider-active-bookings" ref={heading} tabIndex={-1}>Active Bookings</h2>
        <Link to={bookingPaths.provider}>All bookings</Link>
      </div>
      {isLoading && !data && <p role="status">Loading active bookings…</p>}
      {(accessError || error) && <BookingRequestError error={accessError ?? error} fallback="Could not load active bookings." onRetry={retry} />}
      {data?.bookings.length === 0 && page <= lastPage && <p>No active customer bookings.</p>}
      <ul className="booking-lifecycle__cards">
        {data?.bookings.map((booking) => (
          <li key={booking.booking_id}>
            <div className="booking-lifecycle__heading">
              <h3>{booking.customer_name}</h3>
              <BookingStatus status={booking.status} />
            </div>
            <BookingSlotDisplay date={booking.appointment_date} slots={booking.slot_numbers} />
            <p>{booking.service_address}</p>
            <ProviderProgressActions bookingId={booking.booking_id} status={booking.status} eligibility={booking.provider_progress}
              returnFocusRef={heading}
              disabled={isLoading || Boolean(error)} onUpdated={retry}
              onAccessDenied={(denied) => setAccessFailure({ accessToken, error: denied })} />
            <Link to={`${bookingPaths.provider}/${booking.booking_id}`}>View booking</Link>
          </li>
        ))}
      </ul>
      {(lastPage > 1 || page > 1) && (
        <nav className="booking-lifecycle__pagination" aria-label="Active bookings pages">
          <button type="button" className="booking-management__button" disabled={isLoading || page <= 1}
            onClick={() => setPage(page - 1)}>Previous</button>
          <span>Page {page} of {lastPage}</span>
          <button type="button" className="booking-management__button" disabled={isLoading || page >= lastPage}
            onClick={() => setPage(page + 1)}>Next</button>
        </nav>
      )}
    </section>
  );
}
