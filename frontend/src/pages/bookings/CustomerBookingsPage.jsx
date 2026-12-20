import { useCallback, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import BookingActionNotice from "../../components/bookings/BookingActionNotice.jsx";
import BookingListCard from "../../components/bookings/BookingListCard.jsx";
import CustomerBookingActions from "../../components/bookings/CustomerBookingActions.jsx";
import BookingRequestError from "../../components/bookings/BookingRequestError.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { useAuth } from "../../hooks/useAuth.js";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { getCustomerBookings } from "../../services/schedulingService.js";
import { isBookingAccessError } from "../../utils/bookingAccess.js";
import "./CustomerBookingsPage.css";

function CustomerBookingCard({ booking, search, isRefreshing, returnFocusRef, onBookingResult, onAccessDenied }) {
  const status = booking.status?.toLowerCase() || "unknown";

  return (
    <BookingListCard booking={booking} contactLabel="Service provider" contactName={booking.provider_name || "Provider"}
      to={{ pathname: `${bookingPaths.customer}/${booking.booking_id}`, search }}>
      <CustomerBookingActions
        bookingId={booking.booking_id}
        status={status}
        disabled={isRefreshing}
        returnFocusRef={returnFocusRef}
        onResult={onBookingResult}
        onAccessDenied={onAccessDenied}
      />
    </BookingListCard>
  );
}

export default function CustomerBookingsPage() {
  const { search } = useLocation();
  const { accessToken } = useAuth();
  const [notice, setNotice] = useState(null);
  const [accessFailure, setAccessFailure] = useState(null);
  const bookingsHeading = useRef(null);

  const actionAccessError =
    accessFailure?.accessToken === accessToken ? accessFailure?.error : null;

  const denyAccess = useCallback(
    (error) => setAccessFailure({ accessToken, error }),
    [accessToken],
  );

  const request = useBookingRequest(
    actionAccessError ? null : getCustomerBookings,
    {
      keepData: true,
      refreshIntervalMs: 10000,
      refreshKey: accessToken,
    },
  );

  const { isLoading, retry } = request;
  const error = actionAccessError ?? request.error;
  const bookings = request.data?.bookings ?? [];

  if (!actionAccessError && isBookingAccessError(error)) {
    denyAccess(error);
  }

  const currentBookings = bookings.filter((booking) =>
    ["pending", "accepted", "on_the_way", "in_progress", "awaiting_otp"].includes(
      booking.status?.toLowerCase(),
    ),
  );

  const previousBookings = bookings.filter((booking) =>
    ["completed", "declined", "cancelled"].includes(
      booking.status?.toLowerCase(),
    ),
  );

  function handleBookingResult(result) {
    setNotice(result);
    retry();
  }

  if (isLoading && bookings.length === 0) {
    return (
      <main className="booking-list-page">
        <p role="status">Loading your bookings...</p>
      </main>
    );
  }

  if (error) {
    return (
      <main className="booking-list-page">
        <h1>My Bookings</h1>
        <BookingRequestError
          error={error}
          fallback="Unable to load your bookings."
          onRetry={retry}
        />
      </main>
    );
  }

  return (
    <main className="booking-list-page">
      <div className="customer-bookings-heading">
        <h1 ref={bookingsHeading} tabIndex={-1}>
          My Bookings
        </h1>
        <p>View and manage your service booking requests.</p>
      </div>

      <BookingActionNotice notice={notice} />

      <section className="booking-management__panel">
        <div className="customer-bookings-section__heading">
          <h2>Current Bookings</h2>
          <span>{currentBookings.length}</span>
        </div>

        {currentBookings.length === 0 ? (
          <div className="booking-list-empty">
            <h3>No current bookings</h3>
            <p>Your active booking requests will appear here.</p>
          </div>
        ) : (
          <div className="booking-management__list">
            {currentBookings.map((booking) => (
              <CustomerBookingCard
                key={booking.booking_id}
                booking={booking}
                search={search}
                isRefreshing={isLoading}
                returnFocusRef={bookingsHeading}
                onBookingResult={handleBookingResult}
                onAccessDenied={denyAccess}
              />
            ))}
          </div>
        )}
      </section>

      <section className="booking-management__panel">
        <div className="customer-bookings-section__heading">
          <h2>Previous Bookings</h2>
          <span>{previousBookings.length}</span>
        </div>

        {previousBookings.length === 0 ? (
          <div className="booking-list-empty">
            <h3>No previous bookings</h3>
            <p>
              Completed, declined, and cancelled bookings will appear here.
            </p>
          </div>
        ) : (
          <div className="booking-management__list">
            {previousBookings.map((booking) => (
              <CustomerBookingCard
                key={booking.booking_id}
                booking={booking}
                search={search}
              />
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
