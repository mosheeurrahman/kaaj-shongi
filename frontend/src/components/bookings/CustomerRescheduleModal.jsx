import { useEffect, useId, useRef, useState } from "react";
import BookingSlotDisplay from "./BookingSlotDisplay.jsx";
import CustomerSlotPicker from "./CustomerSlotPicker.jsx";
import { useProviderAvailability } from "../../hooks/useProviderAvailability.js";
import { updateCustomerBooking } from "../../services/schedulingService.js";
import { formatBookingAmount } from "../../utils/bookingFormatting.js";
import { estimateReschedule, normalizeSlots } from "../../utils/bookingSchedule.js";
import { isBookingAccessError } from "../../utils/bookingAccess.js";
import "./CustomerRescheduleModal.css";

export default function CustomerRescheduleModal({ details, triggerRef, onClose, onSuccess, onAccessDenied }) {
  const { booking, services } = details;
  const dialogRef = useRef(null);
  const closeRef = useRef(null);
  const submitting = useRef(false);
  const title = useId();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const availability = useProviderAvailability({
    providerId: booking.provider_id,
    initialDate: booking.appointment_date,
    initialSlots: booking.slot_numbers,
    excludeBookingId: booking.booking_id,
  });
  const { date, selectedSlots } = availability;
  const changed = date !== booking.appointment_date
    || JSON.stringify(selectedSlots) !== JSON.stringify(normalizeSlots(booking.slot_numbers));
  const canSubmit = availability.validDate && selectedSlots.length > 0 && changed && !availability.isLoading;
  const estimate = estimateReschedule(services, details, booking.slot_count, selectedSlots.length);

  useEffect(() => {
    if (isBookingAccessError(availability.error)) onAccessDenied?.(availability.error);
  }, [availability.error, onAccessDenied]);

  useEffect(() => {
    const dialog = dialogRef.current;
    const trigger = triggerRef.current;
    dialog.showModal();
    closeRef.current.focus();
    return () => {
      dialog.close();
      if (trigger?.isConnected && !trigger.disabled) trigger.focus();
    };
  }, [triggerRef]);

  async function confirm(event) {
    event.preventDefault();
    if (submitting.current || !canSubmit) return;
    submitting.current = true;
    setSaving(true);
    setError("");
    try {
      const updated = await updateCustomerBooking(booking.booking_id, { appointment_date: date, slot_numbers: selectedSlots });
      onSuccess(updated);
    } catch (requestError) {
      if (isBookingAccessError(requestError) && onAccessDenied) {
        onAccessDenied(requestError);
        return;
      }
      if (requestError.status === 409 || requestError.status === 422) {
        availability.refresh(Array.isArray(requestError.detail?.unavailable_slots) ? requestError.detail.unavailable_slots : []);
      }
      setError(requestError.message || "Unable to reschedule this booking.");
    } finally {
      submitting.current = false;
      setSaving(false);
    }
  }

  return (
    <dialog ref={dialogRef} className="booking-management__dialog customer-reschedule-modal"
      aria-labelledby={title} onCancel={(event) => {
        event.preventDefault();
        if (!submitting.current) onClose();
      }}>
      <form onSubmit={confirm}>
        <h2 id={title}>Reschedule booking</h2>
        <div><h3>Current appointment</h3>
          <BookingSlotDisplay date={booking.appointment_date} slots={booking.slot_numbers} />
        </div>
        {booking.status === "accepted" && (
          <p>Changing the appointment will return this booking to Pending until the provider accepts it again.</p>
        )}
        <CustomerSlotPicker availability={availability} disabled={saving} />
        <div className="customer-reschedule-modal__prices">
          <p>Current total <strong>{formatBookingAmount(details.final_total ?? details.total_amount)}</strong></p>
          <p>Estimated new total <strong>{estimate ? formatBookingAmount(estimate.final_total) : "Select new slots"}</strong></p>
        </div>
        {estimate && <p>The confirmed price will appear after the booking is updated.</p>}
        {error && <p className="booking-management__error" role="alert">{error}</p>}
        <div className="booking-management__actions">
          <button type="button" ref={closeRef} className="booking-management__button" onClick={onClose} disabled={saving}>Close</button>
          <button type="submit" className="booking-management__button" disabled={!canSubmit || saving}>
            {saving ? "Rescheduling…" : "Confirm reschedule"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
