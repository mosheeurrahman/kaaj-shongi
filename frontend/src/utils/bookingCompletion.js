export function isCompletionOtp(value) {
  return typeof value === "string" && value.length === 6 && !/[^0-9]/.test(value);
}

export function otpDeliveryMessage(status) {
  switch (status) {
    case "sent": return "The email service accepted the verification email for delivery.";
    case "failed": return "The verification email could not be sent. Request a new code when available.";
    case "unknown": return "Email delivery is uncertain. Ask the customer to check their inbox and spam folder before requesting another code.";
    case "pending": return "The verification email is awaiting confirmation from the email service.";
    default: return "Email delivery status is unavailable.";
  }
}

export function otpActionFeedback(error, action, now = Date.now()) {
  const detail = error.detail;
  const outcome = detail?.outcome ?? (error.status === 429 ? (action === "verify" ? "blocked" : "cooldown") : null);
  const messages = {
    incorrect: "The verification code is incorrect. Check the latest code with the customer.",
    blocked: "OTP actions are temporarily blocked.",
    cooldown: "Wait before requesting another code.",
  };
  const retryAfter = error.retryAfter;
  const headerDeadline = retryAfter && (/^[0-9]+$/.test(retryAfter) ? now + Number(retryAfter) * 1000 : Date.parse(retryAfter));
  const waitUntil = Math.max(
    headerDeadline || 0,
    detail?.retry_after_seconds > 0 ? now + detail.retry_after_seconds * 1000 : 0,
    Date.parse(detail?.resend_available_at) || 0,
  );
  const fallback = action === "verify"
    ? "Could not confirm the result of verification. Check the booking status before trying again."
    : "Could not confirm the request. Check the booking and email status before requesting another code.";

  return {
    error: true, outcome, waitUntil, receivedAt: now,
    expiresAt: detail?.expires_at,
    remainingAttempts: detail?.remaining_attempts,
    message: messages[outcome] ?? (typeof detail === "string" ? detail : fallback),
  };
}

export function completionDeadlines(state, feedback) {
  const receivedAt = state?.receivedAt ?? 0;
  const latestAction = feedback?.receivedAt >= receivedAt ? feedback : null;

  return {
    expiry: state?.otp_status === "active" ? Date.parse(state.expires_at) || 0 : 0,
    resend: Math.max(
      state?.resend_cooldown_seconds > 0 ? receivedAt + state.resend_cooldown_seconds * 1000 : 0,
      latestAction?.outcome !== "blocked" ? latestAction?.waitUntil ?? 0 : 0,
    ),
    block: Math.max(
      state?.block_remaining_seconds > 0 ? receivedAt + state.block_remaining_seconds * 1000 : 0,
      latestAction?.outcome === "blocked" ? latestAction.waitUntil : 0,
    ),
  };
}

export function formatOtpCountdown(deadline, now) {
  const seconds = Math.max(0, Math.ceil((deadline - now) / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
