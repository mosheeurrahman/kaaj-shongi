import { useId, useRef, useState } from "react";
import { updateBookingProgress } from "../../services/bookingRequestService.js";
import { bookingStatusLabel } from "../../utils/bookingFormatting.js";
import { isBookingAccessError } from "../../utils/bookingAccess.js";
import { otpActionFeedback, otpDeliveryMessage } from "../../utils/bookingCompletion.js";
import BookingConfirmationDialog from "./BookingConfirmationDialog.jsx";
import "./BookingLifecycle.css";

const actionLabels = { on_the_way: "Mark On the Way", in_progress: "Start service", awaiting_otp: "Request Completion" };

export default function ProviderProgressActions({
  bookingId, status, eligibility, onUpdated, onAccessDenied, onBusyChange, returnFocusRef, disabled = false,
}) {
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirmation, setConfirmation] = useState(null);
  const running = useRef(false);
  const feedbackId = useId();
  const next = eligibility?.next_status;
  const label = status === "awaiting_otp" && next === "in_progress" ? "Resume Work"
    : Object.hasOwn(actionLabels, next) ? actionLabels[next] : null;

  async function update() {
    if (running.current || disabled || !label) return;
    running.current = true;
    setBusy(true);
    onBusyChange?.(true);
    setNotice(null);
    try {
      const result = await updateBookingProgress(bookingId, next);
      setNotice(next === "awaiting_otp"
        ? { message: otpDeliveryMessage(result.otp?.delivery_status), error: result.otp?.delivery_status === "failed" }
        : { message: `Booking updated to ${bookingStatusLabel(result.status)}.` });
    } catch (error) {
      if (isBookingAccessError(error) && onAccessDenied) onAccessDenied(error);
      else setNotice(next === "awaiting_otp" ? otpActionFeedback(error, "request")
        : { message: error.status ? error.message : "Could not update booking progress. Refresh the booking and try again.", error: true });
    } finally {
      try {
        await onUpdated?.();
      } finally {
        running.current = false;
        setBusy(false);
        onBusyChange?.(false);
        setConfirmation(null);
      }
    }
  }

  if (!label && !eligibility?.blocked_reason && !notice && !confirmation) return null;

  return (
    <div className="booking-lifecycle__actions">
      {label && <button type="button" className="booking-management__button"
        disabled={disabled || busy} aria-describedby={notice ? feedbackId : undefined}
        onClick={(event) => next === "awaiting_otp" ? setConfirmation(event.currentTarget) : update()}>
        {busy ? "Updating…" : label}
      </button>}
      {eligibility?.blocked_reason && <p role="status" className="booking-lifecycle__muted">{eligibility.blocked_reason}</p>}
      {notice && <p id={feedbackId} role={notice.error ? "alert" : "status"}>{notice.message}</p>}
      {confirmation && <BookingConfirmationDialog
        title="Request Completion" trigger={confirmation} returnFocusRef={returnFocusRef} busy={busy}
        onClose={() => { if (!running.current) setConfirmation(null); }}
        onSubmit={(event) => { event.preventDefault(); if (next === "awaiting_otp") update(); }}
        actions={<button type="submit" className="booking-management__button booking-management__action"
          disabled={disabled || busy || next !== "awaiting_otp"}>{busy ? "Requesting…" : "Send Verification Code"}</button>}
      >
        <p>A verification code will be sent to the customer’s registered email. Ask the customer for the code to complete the booking.</p>
        {!busy && !label && <p role="status">{eligibility?.blocked_reason || "Completion is currently unavailable. Refresh the booking for the latest status."}</p>}
      </BookingConfirmationDialog>}
    </div>
  );
}
