import BookingSlotDisplay from "./BookingSlotDisplay.jsx";
import { formatBookingTime } from "../../utils/bookingFormatting.js";

export default function BookingScheduleHistory({ entries = [], className }) {
  const history = [...entries].sort((first, second) => Date.parse(first.changed_at) - Date.parse(second.changed_at));
  return (
    <section className={className} aria-label="Appointment schedule history">
      <h2>Appointment Schedule History</h2>
      {!history.length ? <p>No appointment changes recorded.</p> : (
        <ol className="schedule-history">
          {history.map((entry, index) => (
            <li key={`${entry.changed_at}-${index}`}>
              <div><h3>Previous appointment</h3>
                <BookingSlotDisplay date={entry.previous_appointment_date} slots={entry.previous_slot_numbers} />
              </div>
              <div><h3>New appointment</h3>
                <BookingSlotDisplay date={entry.new_appointment_date} slots={entry.new_slot_numbers} />
              </div>
              <p>{entry.changed_by === "customer" ? "Changed by customer" : "Changed by provider"} ·{" "}
                <time dateTime={entry.changed_at}>{formatBookingTime(entry.changed_at)}</time>
              </p>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
