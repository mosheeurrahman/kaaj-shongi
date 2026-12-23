import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import BookingRequestError from "./BookingRequestError.jsx";
import SlotStatusLegend from "./SlotStatusLegend.jsx";
import { setSlotAvailability } from "../../services/schedulingService.js";
import { formatAppointmentDate, formatSlotTime, nextScheduleRefresh } from "../../utils/bookingSchedule.js";

function ScheduleSlot({ slot, search, saving, onChange }) {
  const blocked = slot.status === "blocked";
  const style = `schedule-slot schedule-slot--${slot.is_elapsed ? "elapsed" : slot.status}`;
  const time = formatSlotTime(slot.start_time, slot.end_time);
  if (slot.booking_id) {
    return (
      <Link to={{ pathname: slot.booking_id, search }} className={style}>
        <strong>{time}</strong>
        <span>{slot.customer_name || "Customer"}</span>
        <small>{slot.status === "pending" ? "Pending" : "Occupied"}{slot.is_elapsed && " · Elapsed"}</small>
      </Link>
    );
  }

  const action = blocked ? "Make Available" : "Mark Unavailable";
  return (
    <div className={style}>
      <strong>{time}</strong>
      <span>{slot.is_elapsed ? "Elapsed" : blocked ? "Unavailable" : "Available"}</span>
      {slot.can_change && !slot.is_elapsed && (
        <button type="button" className="schedule-action" disabled={saving !== null}
          aria-label={`${action} · ${time}`} onClick={() => onChange(slot.slot_number, blocked)}>
          <svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none"
            stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <rect x="3" y="5" width="18" height="16" rx="2" />
            <path d="M7 3v4m10-4v4M3 10h18" />
            <path d={blocked ? "m8 15 3 3 5-5" : "M8 15h8"} />
          </svg>
          {saving === slot.slot_number ? "Saving…" : action}
        </button>
      )}
    </div>
  );
}

export default function ProviderDailySchedule({ date, onDateChange, request, search }) {
  const { data, error, isLoading, retry } = request;
  const busy = useRef(false);
  const [saving, setSaving] = useState(null);
  const [failure, setFailure] = useState("");

  useEffect(() => {
    if (!data) return;
    const delay = nextScheduleRefresh(date, data.slots);
    if (delay === null) return;
    const timer = window.setTimeout(retry, delay);
    return () => window.clearTimeout(timer);
  }, [data, date, retry]);

  async function changeSlot(number, available) {
    if (busy.current) return;
    busy.current = true;
    setSaving(number);
    setFailure("");
    try {
      await setSlotAvailability(date, number, available);
    } catch (err) {
      setFailure(err.message || "Could not update this slot. Please try again.");
    } finally {
      busy.current = false;
      setSaving(null);
      retry();
    }
  }

  return (
    <section className="booking-management__panel" aria-labelledby="daily-schedule">
      <div className="booking-management__section-heading">
        <h2 id="daily-schedule">Daily Schedule</h2>
        <label className="schedule-date-label">
          Schedule date
          <input className="schedule-date-input" type="date" value={date} disabled={saving !== null}
            onChange={(event) => onDateChange(event.target.value)} />
        </label>
      </div>
      <p className="schedule-caption">{formatAppointmentDate(date)} · Asia/Dhaka</p>
      {failure && <p role="alert" className="schedule-error">{failure}</p>}
      {isLoading && <p role="status">Loading daily schedule…</p>}
      {error && <BookingRequestError error={error} fallback="Could not load the daily schedule." onRetry={retry} />}
      {data && (
        <>
          <ul className="provider-schedule-slots">
            {data.slots.map((slot) => (
              <li key={slot.slot_number}>
                <ScheduleSlot slot={slot} search={search} saving={saving} onChange={changeSlot} />
              </li>
            ))}
          </ul>
          <SlotStatusLegend />
          <button type="button" className="booking-management__button" disabled={saving !== null}
            onClick={() => { setFailure(""); retry(); }}>Refresh schedule</button>
        </>
      )}
    </section>
  );
}
