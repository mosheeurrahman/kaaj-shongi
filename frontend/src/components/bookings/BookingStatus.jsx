import { bookingStatusLabel } from "../../utils/bookingFormatting.js";
import "./BookingStatus.css";

export default function BookingStatus({ status }) {
  return (
    <span className={`booking-management__status booking-management__status--${status}`}>
      {bookingStatusLabel(status)}
    </span>
  );
}
