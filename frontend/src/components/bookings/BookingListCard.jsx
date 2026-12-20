import { Link } from "react-router-dom";
import { formatBookingAmount, formatBookingTime } from "../../utils/bookingFormatting.js";
import BookingServicePrice from "./BookingServicePrice.jsx";
import BookingSlotDisplay from "./BookingSlotDisplay.jsx";
import BookingStatus from "./BookingStatus.jsx";
import "./BookingListCard.css";

export default function BookingListCard({ booking, contactLabel, contactName, to, children }) {
  const count = booking.service_count ?? booking.services?.length ?? 0;
  return (
    <article className="booking-list-card">
      <Link className="booking-list-card__overview" to={to}>
        <div>
          <span className="booking-list-card__label">{contactLabel}</span>
          <h3>{contactName}</h3>
          <span>{count} {count === 1 ? "service" : "services"}</span>
        </div>
        <div>
          <span className="booking-list-card__label">Appointment</span>
          <BookingSlotDisplay date={booking.appointment_date} slots={booking.slot_numbers} />
          <span>{booking.service_address}</span>
        </div>
        <div className="booking-list-card__amount">
          <BookingStatus status={booking.status?.toLowerCase() || "unknown"} />
          <span className="booking-list-card__label">Booking total</span>
          <strong>{formatBookingAmount(booking.final_total ?? booking.total_amount)}</strong>
        </div>
      </Link>
      {booking.services?.map((service) => (
        <div key={service.service_id} className="booking-list-card__service">
          <span>{service.service_name || "Service"}</span>
          <BookingServicePrice perSlot={service.agreed_price} slotCount={booking.slot_count} total={service.service_total} />
        </div>
      ))}
      <footer className="booking-list-card__footer">
        <span>Requested {formatBookingTime(booking.created_at)}</span>
        {children}
        <Link to={to} className="booking-management__button booking-list-card__details">View details</Link>
      </footer>
    </article>
  );
}
