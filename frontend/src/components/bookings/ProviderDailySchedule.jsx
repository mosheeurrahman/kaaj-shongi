import { Link } from "react-router-dom";
import BookingRequestError from "./BookingRequestError.jsx";
import SlotStatusLegend from "./SlotStatusLegend.jsx";
import { formatAppointmentDate, formatSlotTime } from "../../utils/bookingSchedule.js";

export default function ProviderDailySchedule({ date, onDateChange, request, search }) {
  const { data, error, isLoading, retry } = request;
  return (
    <section className="booking-management__panel" aria-labelledby="daily-schedule">
      <div className="booking-management__section-heading">
        <h2 id="daily-schedule">Daily Schedule</h2>
        <label className="schedule-date-label">
          Schedule date
          <input className="schedule-date-input" type="date" value={date} onChange={(event) => onDateChange(event.target.value)} />
        </label>
      </div>
      <p className="schedule-caption">{formatAppointmentDate(date)} · Asia/Dhaka</p>
      {isLoading && <p role="status">Loading daily schedule…</p>}
      {error && <BookingRequestError error={error} fallback="Could not load the daily schedule." onRetry={retry} />}
      {data && (
        <>
          {data.is_holiday && <p>Friday is a holiday.</p>}
          {data.slots.length ? (
            <ul className="provider-schedule-slots">
              {data.slots.map((slot) => {
                const occupied = !data.is_holiday && slot.status !== "free";
                const className = `schedule-slot schedule-slot--${data.is_holiday ? "occupied" : slot.status}`;
                const contents = <>
                  <strong>{formatSlotTime(slot.start_time, slot.end_time)}</strong>
                  <span>{data.is_holiday ? "Holiday" : occupied ? slot.customer_name || "Customer" : "Free"}</span>
                  {occupied && slot.status === "pending" && <small>Pending</small>}
                </>;
                return (
                  <li key={slot.slot_number}>
                    {occupied && slot.booking_id ? (
                      <Link to={{ pathname: slot.booking_id, search }} className={className}>{contents}</Link>
                    ) : <div className={className}>{contents}</div>}
                  </li>
                );
              })}
            </ul>
          ) : <p>No schedule slots are available for this date.</p>}
          <SlotStatusLegend />
          <button type="button" className="booking-management__button" onClick={retry}>Refresh schedule</button>
        </>
      )}
    </section>
  );
}
