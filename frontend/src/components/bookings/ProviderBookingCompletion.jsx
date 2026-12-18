import { useEffect, useId, useRef, useState } from "react";
import { resendBookingOtp, verifyBookingOtp } from "../../services/bookingRequestService.js";
import { isBookingAccessError } from "../../utils/bookingAccess.js";
import { completionDeadlines, formatOtpCountdown, isCompletionOtp, otpActionFeedback, otpDeliveryMessage } from "../../utils/bookingCompletion.js";
import BookingActionNotice from "./BookingActionNotice.jsx";
import BookingRequestError from "./BookingRequestError.jsx";
import "./ProviderBookingCompletion.css";

function useCompletionClock({ expiry, resend, block }, refresh) {
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    let lastTick = Date.now();
    const deadlines = [expiry, resend, block].filter((deadline) => deadline > lastTick);
    let timer;

    function tick() {
      const current = Date.now();
      setNow(current);
      if (deadlines.some((deadline) => deadline > lastTick && deadline <= current)) refresh();
      lastTick = current;
      const next = Math.min(...deadlines.filter((deadline) => deadline > current));
      if (Number.isFinite(next)) timer = window.setTimeout(tick, Math.min(1000, next - current));
    }

    tick();
    return () => window.clearTimeout(timer);
  }, [expiry, resend, block, refresh]);

  return now;
}

function VerificationForm({ canVerify, canResend, freshCode, busy, onVerify, onResend }) {
  const [code, setCode] = useState("");

  return (
    <form className="provider-booking-completion__form" onSubmit={(event) => {
      event.preventDefault();
      if (canVerify && isCompletionOtp(code)) onVerify(code);
    }}>
      <label>
        Six-digit verification code
        <input type="text" inputMode="numeric" autoComplete="off" disabled={!canVerify}
          value={code} onChange={(event) => {
            const value = event.target.value;
            if (value.length <= 6 && !/[^0-9]/.test(value)) setCode(value);
          }} />
      </label>
      <div className="booking-management__actions">
        <button type="submit" className="booking-management__button booking-management__action"
          disabled={!canVerify || !isCompletionOtp(code)}>{busy === "verify" ? "Verifying…" : "Verify OTP"}</button>
        <button type="button" className="booking-management__button" disabled={!canResend} onClick={onResend}>
          {busy === "resend" ? "Requesting…" : freshCode ? "Request New OTP" : "Resend OTP"}
        </button>
      </div>
    </form>
  );
}

function completionRestriction(state) {
  if (state.dispute_active) return "An unresolved dispute is preventing completion. Check the dispute section for updates.";
  if (state.refund_referral) return "Completion is on hold because an administrator referred this booking for a refund.";
  if (state.rework_required) return "Additional work is required. Use Resume Work when available, then request completion again once the work is done.";
  if (state.dispute_restricted) return "A dispute decision is preventing completion.";
  return null;
}

export default function ProviderBookingCompletion({
  bookingId, request, disabled, onUpdated, onVerified, onAccessDenied,
}) {
  const headingId = useId();
  const [busy, setBusy] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const running = useRef(false);
  const { data: state, error, isLoading, retry } = request;
  const deadlines = completionDeadlines(state, feedback);
  const now = useCompletionClock(deadlines, retry);
  const restriction = state && completionRestriction(state);
  const isAwaiting = state?.status === "awaiting_otp";
  const available = isAwaiting && !restriction && !error && !isLoading && !busy && !disabled;
  const canVerify = available && state.verification_allowed === true;
  const canResend = available && state.resend_allowed === true;
  const attempts = (state?.otp_status === "active" || state?.otp_status === "blocked")
    && feedback?.expiresAt && Date.parse(feedback.expiresAt) === Date.parse(state.expires_at)
    ? feedback.remainingAttempts : null;

  async function submit(action, code) {
    if (running.current || (action === "verify" ? !canVerify || !isCompletionOtp(code) : !canResend)) return;
    running.current = true;
    setBusy(action);
    setFeedback(null);
    try {
      if (action === "verify") {
        const result = await verifyBookingOtp(bookingId, code);
        if (result.status === "completed") onVerified();
      } else {
        const { otp } = await resendBookingOtp(bookingId);
        setFeedback({
          receivedAt: Date.now(),
          waitUntil: Date.parse(otp.resend_available_at) || 0,
          error: otp.delivery_status === "failed",
          message: otp.delivery_status === "sent" ? "A new verification email was accepted for delivery." : otpDeliveryMessage(otp.delivery_status),
        });
      }
    } catch (error) {
      if (isBookingAccessError(error)) onAccessDenied(error);
      else setFeedback(otpActionFeedback(error, action));
    } finally {
      try {
        await onUpdated();
      } finally {
        running.current = false;
        setBusy(null);
      }
    }
  }

  return (
    <section className="booking-management__panel provider-booking-completion" aria-labelledby={headingId}>
      <h2 id={headingId}>Completion verification</h2>
      {isLoading && <p role="status">Checking completion status…</p>}
      {error && <BookingRequestError error={error} fallback="Could not check completion status." onRetry={onUpdated} />}
      {state && !isAwaiting && <p role="status">The booking is no longer awaiting verification. Refresh to show the latest booking status.</p>}
      {isAwaiting && <>
        {restriction && <p className="booking-lifecycle__closed" role="status">{restriction}</p>}
        {state.verification_allowed && !restriction && <p>Ask the customer for the latest six-digit code from their registered email.</p>}
        {state.delivery_status && state.otp_status !== "invalidated" && <p>{otpDeliveryMessage(state.delivery_status)}</p>}
        {state.otp_status === "expired" && <p>The verification code has expired. Request a new code when available.</p>}
        {state.otp_status === "invalidated" && <p>The previous code is no longer valid.</p>}
        {state.resend_limit_reached && <p>The resend limit has been reached. Check the status again later.</p>}
        {!restriction && !state.verification_allowed && !state.resend_allowed && !state.resend_limit_reached
          && !deadlines.block && !deadlines.resend && state.delivery_status !== "pending" && (
          <p>OTP actions are currently unavailable. Refresh the status to check again.</p>
        )}
        <dl className="booking-lifecycle__facts provider-booking-completion__timers">
          {deadlines.expiry > now && <div><dt>Code expires in</dt><dd role="timer">{formatOtpCountdown(deadlines.expiry, now)}</dd></div>}
          {deadlines.resend > now && <div><dt>Resend cooldown</dt><dd role="timer">{formatOtpCountdown(deadlines.resend, now)}</dd></div>}
          {deadlines.block > now && <div><dt>OTP actions blocked for</dt><dd role="timer">{formatOtpCountdown(deadlines.block, now)}</dd></div>}
          {attempts != null && <div><dt>Remaining attempts</dt><dd>{attempts}</dd></div>}
        </dl>
        <VerificationForm key={`${state.expires_at}:${state.otp_status}`} canVerify={canVerify} canResend={canResend}
          freshCode={state.fresh_otp_allowed && state.resend_allowed} busy={busy}
          onVerify={(code) => submit("verify", code)} onResend={() => submit("resend")} />
      </>}
      <BookingActionNotice notice={feedback} />
      {!error && <button type="button" className="booking-management__button" disabled={isLoading || Boolean(busy) || disabled}
        onClick={onUpdated}>Refresh status</button>}
    </section>
  );
}
