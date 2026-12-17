import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import {
  acceptBooking,
  cancelBooking,
  declineBooking,
  getCancellationEligibility,
} from "../../services/bookingRequestService.js";
import BookingSlotDisplay from "./BookingSlotDisplay.jsx";
import { isBookingAccessError } from "../../utils/bookingAccess.js";
import "./BookingActions.css";

const actions = {
  accept: {
    label: "Accept",
    message: "Are you sure you want to accept this booking?",
    processing: "Accepting…",
    success: "Booking accepted.",
    submit: acceptBooking,
  },
  decline: {
    label: "Decline",
    message: "Are you sure you want to decline this booking?",
    reasonLabel: "Reason for declining",
    processing: "Declining…",
    success: "Booking declined.",
    submit: declineBooking,
  },
  cancel: {
    label: "Cancel",
    message: "This booking is eligible for cancellation.",
    reasonLabel: "Reason for cancellation",
    processing: "Cancelling…",
    success: "Booking cancelled.",
    submit: cancelBooking,
  },
};

function actionErrorMessage(error, fallback) {
  if (error.status >= 400 && error.status < 500) return error.message;
  return fallback;
}

function BookingActionDialog({ action, bookingId, trigger, returnFocusRef, onClose, onResult, onAccessDenied }) {
  const { label, message, reasonLabel, processing, success, submit } = actions[action];
  const dialogRef = useRef(null);
  const closeRef = useRef(null);
  const submitting = useRef(false);
  const titleId = useId();
  const [reason, setReason] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const checkEligibility = useCallback((signal) => getCancellationEligibility(bookingId, signal), [bookingId]);
  const eligibility = useBookingRequest(action === "cancel" ? checkEligibility : null);
  const canSubmit = action !== "cancel" || eligibility.data?.can_cancel === true;
  const cancellationUnavailable = eligibility.data?.can_cancel === false;
  const trimmedReason = reason.trim();
  const hasInvalidReason = action === "cancel" && trimmedReason.includes("\0");
  const needsValidReason = reasonLabel && (!trimmedReason || hasInvalidReason);

  useEffect(() => {
    if (isBookingAccessError(eligibility.error)) onAccessDenied?.(eligibility.error);
  }, [eligibility.error, onAccessDenied]);

  useEffect(() => {
    const dialog = dialogRef.current;
    const returnFocus = returnFocusRef.current;
    dialog.showModal();
    closeRef.current.focus();

    return () => {
      dialog.close();
      if (trigger.isConnected && !trigger.disabled) trigger.focus();
      else returnFocus?.focus();
    };
  }, [trigger, returnFocusRef]);

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitting.current || !canSubmit || needsValidReason) return;

    submitting.current = true;
    setIsSubmitting(true);
    setSubmitError("");

    try {
      await submit(bookingId, trimmedReason);
      onResult({ message: success });
      onClose();
    } catch (error) {
      const text = actionErrorMessage(error, `Could not ${action} the booking. Please try again.`);
      if (isBookingAccessError(error) && onAccessDenied) {
        onAccessDenied(error);
        onClose();
      } else if (error.status === 409) {
        onResult({ message: text, error: true });
        onClose();
      } else {
        setSubmitError(text);
      }
    } finally {
      submitting.current = false;
      setIsSubmitting(false);
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="booking-management__dialog"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        if (!submitting.current) onClose();
      }}
    >
      <form onSubmit={handleSubmit}>
        <h2 id={titleId}>{cancellationUnavailable ? "Cancellation Not Available" : `${label} Booking`}</h2>
        {eligibility.isLoading && <p role="status">Checking cancellation eligibility…</p>}
        {eligibility.error && (
          <p role="alert" className="booking-management__error">
            {actionErrorMessage(eligibility.error, "Could not check cancellation eligibility.")}
          </p>
        )}
        {cancellationUnavailable && <p>{eligibility.data.reason}</p>}
        {canSubmit && (
          <>
            <p>{message}</p>
            {action === "cancel" && (
              <>
                <BookingSlotDisplay date={eligibility.data.appointment_date} slots={eligibility.data.slot_numbers} />
                <p>{eligibility.data.minutes_remaining} minutes remaining · {eligibility.data.minimum_notice_minutes} minutes' minimum notice</p>
              </>
            )}
            {reasonLabel && (
              <label className="booking-management__reason">
                {reasonLabel}
                <textarea rows={4} required value={reason} disabled={isSubmitting} onChange={(event) => setReason(event.target.value)} />
              </label>
            )}
            {hasInvalidReason && <p role="alert">The cancellation reason contains an invalid character.</p>}
          </>
        )}
        {submitError && <p role="alert" className="booking-management__error">{submitError}</p>}
        <div className="booking-management__actions">
          <button ref={closeRef} type="button" className="booking-management__button" onClick={onClose} disabled={isSubmitting}>
            Close
          </button>
          {eligibility.error && (
            <button type="button" className="booking-management__button" onClick={eligibility.retry}>
              Retry Check
            </button>
          )}
          {canSubmit && (
            <button
              type="submit"
              className="booking-management__button booking-management__action"
              data-action={action}
              disabled={isSubmitting || Boolean(needsValidReason)}
            >
              {isSubmitting ? processing : `Yes, ${label}`}
            </button>
          )}
        </div>
      </form>
    </dialog>
  );
}

export default function BookingActions({ bookingId, available, disabled, returnFocusRef, onResult, onAccessDenied }) {
  const [selection, setSelection] = useState(null);
  if (!available) return null;

  return (
    <div className="booking-management__actions">
      {available.map((action) => (
        <button
          key={action}
          type="button"
          className="booking-management__button booking-management__action"
          data-action={action}
          disabled={disabled}
          onClick={(event) => setSelection({ action, trigger: event.currentTarget })}
        >
          {actions[action].label}
        </button>
      ))}
      {selection && (
        <BookingActionDialog
          action={selection.action}
          trigger={selection.trigger}
          bookingId={bookingId}
          returnFocusRef={returnFocusRef}
          onClose={() => setSelection(null)}
          onResult={onResult}
          onAccessDenied={onAccessDenied}
        />
      )}
    </div>
  );
}
