import { useEffect, useRef } from "react";
import BookingAttachments from "./BookingAttachments.jsx";
import { BookingPriceBreakdown } from "./BookingQuoteReview.jsx";

export default function BookingConfirmation({ booking, titleId, onBack }) {
  const heading = useRef(null);

  useEffect(() => {
    heading.current?.focus();
  }, []);

  return (
    <div className="service-details booking-form">
      <button className="refresh-button" type="button" onClick={onBack}>Back to Service Details</button>
      <h2 id={titleId} ref={heading} tabIndex={-1}>{booking.message}</h2>
      <dl className="service-details-facts">
        <div><dt>Booking ID</dt><dd>{booking.booking_id}</dd></div>
        <div><dt>Status</dt><dd>{booking.status}</dd></div>
      </dl>
      <h3>Booking prices</h3>
      <BookingPriceBreakdown price={booking} />
      <BookingAttachments booking={booking} />
    </div>
  );
}
