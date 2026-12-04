import { useEffect, useId, useRef, useState } from "react";
import { useAuth } from "../auth/useAuth.js";
import { getCustomerBooking } from "../services/customerBookings.js";
import { canEditBooking } from "../utils/customerBookings.js";
import { formatPrice } from "../utils/formatPrice.js";
import { formRequestErrors } from "../utils/formRequestErrors.js";
import BookingAttachments from "./BookingAttachments.jsx";
import PendingBookingEditor from "./PendingBookingEditor.jsx";

export default function CustomerBookingDetails({ bookingId, customerId, onBack, onChanged }) {
  const { user, authenticatedRequest } = useAuth();
  const id = useId();
  const heading = useRef(null);
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState(null);

  useEffect(() => {
    heading.current?.focus();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    async function loadDetail() {
      try {
        const data = await getCustomerBooking(authenticatedRequest, bookingId, customerId, controller.signal);
        if (!controller.signal.aborted) setDetail(data);
      } catch (error) {
        if (!controller.signal.aborted) setError(formRequestErrors(error).message);
      }
    }
    void loadDetail();
    return () => controller.abort();
  }, [authenticatedRequest, bookingId, customerId, attempt]);

  function reload() {
    setDetail(null);
    setError("");
    setAttempt((previous) => previous + 1);
  }

  function finishEdit(message, failed) {
    setSaving(false);
    setEditing(false);
    setFeedback({ message, failed });
    reload();
    onChanged();
  }

  const booking = detail?.booking;
  const editable = canEditBooking(user, booking);

  return (
    <section className="service-details customer-booking-details" aria-labelledby={`${id}-heading`}>
      <button className="refresh-button" type="button" onClick={onBack} disabled={saving}>Back to My Bookings</button>
      <h3 id={`${id}-heading`} ref={heading} tabIndex={-1}>Booking details</h3>

      {feedback && <p role={feedback.failed ? "alert" : "status"}>{feedback.message}</p>}
      {!detail && !error && <p role="status">Loading booking details…</p>}
      {error && (
        <>
          <p className="account-error" role="alert">{error}</p>
          <button className="refresh-button" type="button" onClick={reload}>Retry details</button>
        </>
      )}
      {detail && (
        <>
          <dl className="service-details-facts">
            <div><dt>Booking reference</dt><dd>{booking.booking_id}</dd></div>
            <div><dt>Provider</dt><dd>{booking.provider_name}</dd></div>
            <div><dt>Appointment</dt><dd><time dateTime={booking.appointment_at}>{new Date(booking.appointment_at).toLocaleString()}</time></dd></div>
            <div><dt>Service address</dt><dd>{booking.service_address}</dd></div>
            <div><dt>Status</dt><dd className="booking-status">{booking.status}</dd></div>
          </dl>
          {editable && !editing && (
            <button className="refresh-button" type="button" onClick={() => {
              setFeedback(null);
              setEditing(true);
            }}>
              Edit pending booking
            </button>
          )}
          {editable && editing && (
            <PendingBookingEditor
              detail={detail}
              saving={saving}
              onSavingChange={setSaving}
              onCancel={() => setEditing(false)}
              onSaved={(message) => finishEdit(message, false)}
              onUnavailable={(message) => finishEdit(message, true)}
            />
          )}

          <h4>Booked services</h4>
          <ul className="service-grid">
            {detail.services.map((service) => (
              <li className="service-card" key={service.service_id}>
                <h5>{service.service_name}</h5>
                <p>Agreed price <strong>{formatPrice(service.agreed_price)}</strong></p>
                <p className="service-details-text">{service.problem_description?.trim() || "No problem description provided."}</p>
              </li>
            ))}
          </ul>

          <h4>Agreed price breakdown</h4>
          <dl className="booking-quote-prices">
            <div><dt>Subtotal</dt><dd>{formatPrice(detail.subtotal)}</dd></div>
            <div><dt>Platform fee</dt><dd>{formatPrice(detail.platform_fee)}</dd></div>
            <div><dt>Tax</dt><dd>{formatPrice(detail.tax_amount)}</dd></div>
            <div className="booking-quote-total"><dt><strong>Final total</strong></dt><dd><strong>{formatPrice(detail.total_amount)}</strong></dd></div>
          </dl>
          <BookingAttachments booking={{ ...booking, services: detail.services }} allowUpload={false} />
        </>
      )}
    </section>
  );
}
