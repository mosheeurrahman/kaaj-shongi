import { useEffect, useId, useRef, useState } from "react";
import { useAuth } from "../auth/useAuth.js";
import { getCustomerBookings } from "../services/customerBookings.js";
import { groupBookings } from "../utils/customerBookings.js";
import { formatPrice } from "../utils/formatPrice.js";
import { formRequestErrors } from "../utils/formRequestErrors.js";
import CustomerBookingDetails from "./CustomerBookingDetails.jsx";

export default function CustomerBookings({ visible, historyVersion, bookingId, onOpenBooking, onBack }) {
  const { user, authenticatedRequest } = useAuth();
  const customerId = user.user_id;
  const id = useId();
  const heading = useRef(null);
  const selection = useRef(null);
  const restoreFocus = useRef(false);
  const [result, setResult] = useState({ status: "loading", bookings: [] });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (visible && !bookingId) {
      if (restoreFocus.current && selection.current?.isConnected) selection.current.focus();
      else heading.current?.focus();
      restoreFocus.current = false;
    }
  }, [visible, bookingId]);

  useEffect(() => {
    if (!visible) return;
    const controller = new AbortController();

    async function loadHistory() {
      setResult((current) => ({ ...current, status: "loading" }));
      try {
        const bookings = await getCustomerBookings(authenticatedRequest, customerId, controller.signal);
        if (!controller.signal.aborted) setResult({ status: "loaded", bookings });
      } catch (error) {
        if (!controller.signal.aborted) {
          setResult((current) => ({ ...current, status: "error", message: formRequestErrors(error).message }));
        }
      }
    }

    void loadHistory();
    return () => controller.abort();
  }, [authenticatedRequest, customerId, attempt, historyVersion, visible]);

  function reloadHistory() {
    setAttempt((previous) => previous + 1);
  }

  function goBack() {
    restoreFocus.current = true;
    onBack();
  }

  function openBooking(id, event) {
    selection.current = event.currentTarget;
    onOpenBooking(id);
  }

  const { current, past } = groupBookings(result.bookings);

  return (
    <section className="service-listing customer-bookings" aria-labelledby={`${id}-heading`} hidden={!visible}>
      <h2 id={`${id}-heading`} ref={heading} tabIndex={-1}>My Bookings</h2>
      <div hidden={Boolean(bookingId)}>
        {result.status === "loading" && <p role="status">Loading your bookings…</p>}
        {result.status === "error" && (
          <>
            <p className="account-error" role="alert">{result.message}</p>
            <button className="refresh-button" type="button" onClick={reloadHistory}>Retry bookings</button>
          </>
        )}
        {result.status === "loaded" && result.bookings.length === 0 && <p role="status">You don’t have any bookings yet.</p>}
        {result.bookings.length > 0 && (
          <>
            <BookingGroup title="Current bookings" bookings={current} onSelect={openBooking} />
            <BookingGroup title="Past bookings" bookings={past} onSelect={openBooking} />
          </>
        )}
      </div>
      {bookingId && (
        <CustomerBookingDetails
          key={bookingId}
          bookingId={bookingId}
          customerId={customerId}
          onBack={goBack}
          onChanged={reloadHistory}
        />
      )}
    </section>
  );
}

function BookingGroup({ title, bookings, onSelect }) {
  return (
    <section className="customer-booking-group" aria-label={title}>
      <h3>{title}</h3>
      {bookings.length === 0 ? (
        <p>No {title.toLowerCase()}.</p>
      ) : (
        <ul className="service-grid">
          {bookings.map((booking) => (
            <li className="service-card" key={booking.booking_id}>
              <h4>{booking.provider_name}</h4>
              <dl className="provider-summary customer-booking-facts">
                <div><dt>Booking reference</dt><dd>{booking.booking_id}</dd></div>
                <div><dt>Appointment</dt><dd><time dateTime={booking.appointment_at}>{new Date(booking.appointment_at).toLocaleString()}</time></dd></div>
                <div><dt>Status</dt><dd className="booking-status">{booking.status}</dd></div>
                <div><dt>Final total</dt><dd>{formatPrice(booking.total_amount)}</dd></div>
              </dl>
              <button
                className="refresh-button service-card-action"
                aria-label={`View booking ${booking.booking_id}`}
                type="button"
                onClick={(event) => onSelect(booking.booking_id, event)}
              >
                View details
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
