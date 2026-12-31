import { useId } from "react";
import SlotStatusLegend from "./SlotStatusLegend.jsx";
import { formatAppointmentDate, formatSlotTime } from "../../utils/bookingSchedule.js";

const slotLabels = {
  free: "Available", pending: "Pending", occupied: "Occupied", blocked: "Unavailable", elapsed: "Elapsed",
};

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
          {!data.is_date_available && <p role="status">No slots are available on this date. Choose another date.</p>}
          <div className="customer-slot-picker__slots" role="group" aria-label="Appointment slots">
            {data.slots.map((slot) => {
              const available = data.is_date_available && slot.is_available && slot.status === "free";
              const selected = selectedSlots.includes(slot.slot_number);
              const status = slot.is_elapsed ? "elapsed" : slot.status;
              const label = slotLabels[status];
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
