import { formatAppointmentDate, formatBookingSlot, isCalendarDate, normalizeSlots } from "../../utils/bookingSchedule.js";
import "./SchedulingSlots.css";

export default function BookingSlotDisplay({ date, slots, detailed = false }) {
  const selected = normalizeSlots(slots);
  return (
    <div className="booking-slot-display">
      {isCalendarDate(date) ? <time dateTime={date}>{formatAppointmentDate(date)}</time> : <span>Date unavailable</span>}
      {detailed && <span>{selected.length} {selected.length === 1 ? "selected slot" : "selected slots"}</span>}
      {selected.length ? (
        <ul aria-label="Selected appointment slots">
          {selected.map((slot) => <li key={slot}>{formatBookingSlot(slot)}</li>)}
        </ul>
      ) : <span>Slot information unavailable</span>}
    </div>
  );
}
