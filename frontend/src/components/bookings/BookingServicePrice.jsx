import { formatBookingAmount } from "../../utils/bookingFormatting.js";

export default function BookingServicePrice({ perSlot, slotCount, total }) {
  return (
    <span className="booking-service-price">
      <small>{formatBookingAmount(perSlot)} per slot × {slotCount}</small>
      <strong>{formatBookingAmount(total)}</strong>
    </span>
  );
}
