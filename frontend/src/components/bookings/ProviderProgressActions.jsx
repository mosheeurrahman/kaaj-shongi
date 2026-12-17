import { useId, useRef, useState } from "react";
import { updateBookingProgress } from "../../services/bookingRequestService.js";
import { bookingStatusLabel } from "../../utils/bookingFormatting.js";
import { isBookingAccessError } from "../../utils/bookingAccess.js";
import "./BookingLifecycle.css";

const actionLabels = { on_the_way: "Mark On the Way", in_progress: "Start service", completed: "Complete service" };

export default function ProviderProgressActions({ bookingId, eligibility, onUpdated, onAccessDenied, disabled = false }) {
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const feedbackId = useId();
  const next = eligibility?.next_status;

  async function update() {
    if (running.current || disabled || !next) return;
    running.current = true;
    setBusy(true);
    setNotice(null);
    try {
      const result = await updateBookingProgress(bookingId, next);
      setNotice({ message: `Booking updated to ${bookingStatusLabel(result.status)}.` });
    } catch (error) {
      if (isBookingAccessError(error) && onAccessDenied) onAccessDenied(error);
      else setNotice({ message: error.message || "Could not update booking progress.", error: true });
    } finally {
      try {
        await onUpdated?.();
      } finally {
        running.current = false;
        setBusy(false);
      }
    }
  }

  return (
    <div className="booking-lifecycle__actions">
      {next && <button type="button" className="booking-management__button"
        disabled={disabled || busy} aria-describedby={notice ? feedbackId : undefined} onClick={update}>
        {busy ? "Updating…" : actionLabels[next]}
      </button>}
      {eligibility?.blocked_reason && <p className="booking-lifecycle__muted">{eligibility.blocked_reason}</p>}
      {notice && <p id={feedbackId} role={notice.error ? "alert" : "status"}>{notice.message}</p>}
    </div>
  );
}
