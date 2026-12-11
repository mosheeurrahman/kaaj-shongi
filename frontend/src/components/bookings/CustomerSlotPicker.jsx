import { useId } from "react";
import SlotStatusLegend from "./SlotStatusLegend.jsx";
import { formatAppointmentDate, formatSlotTime } from "../../utils/bookingSchedule.js";

export default function CustomerSlotPicker({ availability, disabled = false }) {
  const id = useId();
  const { date, first, last, validDate, changeDate, selectedSlots, toggleSlot, data, isLoading, error, refresh } = availability;

  return (
    <fieldset className="customer-slot-picker" disabled={disabled}>
      <legend>Select appointment</legend>
      <label htmlFor={id}>Appointment date</label>
      <input className="schedule-date-input" id={id} type="date" min={first} max={last} value={date}
        onChange={(event) => changeDate(event.target.value)} required aria-invalid={Boolean(date && !validDate)} />
      <p className="schedule-caption">Asia/Dhaka · {date && validDate ? formatAppointmentDate(date) : "Choose a date"}</p>
      {!validDate && date && (
        <p role="alert" className="schedule-error">Choose a date from today through the next 30 days.</p>
      )}
      {isLoading && <p role="status">Loading availability…</p>}
      {error && (
        <div className="schedule-error">
          <p role="alert">{error.message || "Could not load provider availability."}</p>
          <button type="button" className="booking-management__button" onClick={() => refresh()}>Retry availability</button>
        </div>
      )}
      {data && (
        <>
          {data.is_holiday && <p role="status">Friday is a holiday. Appointments are unavailable.</p>}
          {!data.is_holiday && !data.is_date_available && <p role="status">No selectable slots remain on this date.</p>}
          <div className="customer-slot-picker__slots" role="group" aria-label="Appointment slots">
            {data.slots.map((slot) => {
              const available = !data.is_holiday && data.is_date_available && slot.is_available && slot.status === "free";
              const selected = selectedSlots.includes(slot.slot_number);
              const status = data.is_holiday ? "occupied" : slot.status;
              const label = data.is_holiday ? "Holiday"
                : status === "free" && !available ? "Unavailable"
                : status.charAt(0).toUpperCase() + status.slice(1);
              return (
                <button
                  type="button" className={`schedule-slot schedule-slot--${status}`} key={slot.slot_number}
                  disabled={!available || isLoading} aria-pressed={selected} onClick={() => toggleSlot(slot.slot_number)}
                >
                  <span><strong>{formatSlotTime(slot.start_time, slot.end_time)}</strong>
                    {slot.reason && <small>{slot.reason}</small>}
                  </span>
                  <span>{selected ? "✓ Selected" : label}</span>
                </button>
              );
            })}
          </div>
          <SlotStatusLegend />
        </>
      )}
      <output aria-live="polite">Selected slots: {selectedSlots.length}</output>
    </fieldset>
  );
}
