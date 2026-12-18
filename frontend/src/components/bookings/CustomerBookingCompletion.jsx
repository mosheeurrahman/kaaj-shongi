import { useId } from "react";
import BookingRequestError from "./BookingRequestError.jsx";

const deliveryMessages = {
  sent: "The verification email was submitted for delivery. Check the email address registered to your account, including your spam folder.",
  pending: "The verification email is awaiting confirmation from the email service.",
  failed: "The verification email could not be sent. Ask your provider to request a new code when available.",
  unknown: "Email delivery is uncertain. Check your inbox and spam folder before asking the provider for another code.",
};

function CompletionInstructions({ state, latestDispute }) {
  if (state.dispute_active) return <p role="status">Completion is on hold while your dispute is unresolved.</p>;
  if (state.refund_referral) return <p role="status">Your dispute was referred to the refund workflow. Completion is on hold.</p>;
  if (state.rework_required) return <p role="status">The administrator requires the provider to do additional work before completion.</p>;
  if (state.dispute_restricted) return <p role="status">A dispute decision is currently preventing completion.</p>;

  const resolution = latestDispute?.resolution;
  const hasCurrentCode = state.otp_status === "active";

  return <>
    {resolution === "resume_completion" && <p>The administrator allowed completion to resume. A fresh verification code may be sent.</p>}
    {resolution === "dismissed" && <p>The administrator dismissed the dispute. Completion can continue when eligible.</p>}
    {state.otp_status === "blocked" && <p>Verification is temporarily blocked. Wait for your provider to confirm when it can resume.</p>}
    {state.otp_status === "expired" && <p>The verification code expired. Ask your provider to request a new code when available.</p>}
    {state.otp_status === "invalidated" && <p>The previous code is no longer valid. Wait for a new verification email.</p>}
    {state.otp_status === "none" && <p>Check back for the verification email status.</p>}
    {hasCurrentCode && <>
      <p>{deliveryMessages[state.delivery_status] ?? "Email delivery status is unavailable."}</p>
      {["sent", "unknown"].includes(state.delivery_status) && (
        <p>Share the code with your provider only after you are satisfied the service is complete.</p>
      )}
    </>}
  </>;
}

export default function CustomerBookingCompletion({ request, latestDispute, onRefresh }) {
  const headingId = useId();
  const { data, error, isLoading } = request;
  if (data?.status && data.status !== "awaiting_otp" && !isLoading && !error) return null;

  return (
    <section className="booking-details-card customer-booking-completion" aria-labelledby={headingId}>
      <div className="customer-booking-completion__heading">
        <h2 id={headingId}>Completion verification</h2>
        {!error && <button type="button" className="booking-management__button" disabled={isLoading} onClick={onRefresh}>
          Refresh status
        </button>}
      </div>
      {isLoading && <p role="status">Checking completion status…</p>}
      {error && <BookingRequestError error={error} fallback="Could not check completion status." onRetry={onRefresh} />}
      {!isLoading && !error && data?.status === "awaiting_otp" && <CompletionInstructions state={data} latestDispute={latestDispute} />}
    </section>
  );
}
