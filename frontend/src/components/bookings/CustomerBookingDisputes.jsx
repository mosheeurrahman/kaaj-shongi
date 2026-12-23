import { useCallback, useState } from "react";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { discardComplaint, getComplaint, startDisputeCheckout } from "../../services/bookingRequestService.js";
import BookingDisputes from "./BookingDisputes.jsx";
import StatementForm from "./StatementForm.jsx";
import BookingRequestError from "./BookingRequestError.jsx";

export default function CustomerBookingDisputes({ bookingId, request, canReport, completionUnavailable, awaitingOtp, onUpdated }) {
  const load = useCallback((signal) => getComplaint(bookingId, signal), [bookingId]);
  const draft = useBookingRequest(awaitingOtp ? load : null, {
    keepData: true, refreshKey: request.data, refreshIntervalMs: 30000,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const complaint = draft.data;
  const disabled = busy || completionUnavailable || request.isLoading || Boolean(request.error)
    || draft.isLoading || Boolean(draft.error);

  async function handleDraft(discard) {
    if (disabled) return;
    setBusy(true);
    setError("");
    try {
      if (discard) {
        await discardComplaint(bookingId, complaint.intent_id);
        draft.retry();
      } else {
        const session = await startDisputeCheckout(bookingId, complaint.intent_id);
        const url = new URL(session.checkout_url);
        if (url.origin !== "https://checkout.stripe.com") throw new Error("Unexpected checkout address.");
        window.location.assign(url.href);
      }
    } catch (failure) {
      setError(failure.message || "Checkout could not be confirmed. Refresh before retrying.");
      draft.retry();
      request.retry();
    } finally {
      setBusy(false);
    }
  }

  return <div className="customer-booking-disputes">
    <BookingDisputes request={request} className="booking-details-card" onRefresh={onUpdated} />
    {error && <p role="alert">{error}</p>}
    {draft.error && <BookingRequestError error={draft.error} fallback="Could not check your draft." onRetry={draft.retry} />}
    {(complaint || (canReport && complaint === null)) && <section className="booking-details-card booking-disputes">
      <h2>Report a problem</h2>
      <p>Pay the full booking total through Stripe to submit your complaint. Saving a draft leaves OTP verification available.
        Starting checkout pauses verification. Confirmed payment submits the dispute automatically.</p>
      <p>Stripe Sandbox · Test payments only. Unpaid drafts expire after 24 hours.</p>
      {!complaint ? <StatementForm bookingId={bookingId} onUpdated={draft.retry} disabled={disabled} /> : <>
        <p className="booking-management__history-reason">{complaint.description}</p>
        {complaint.attachment_path_present && <p>One image saved.</p>}
        {complaint.status === "reconciliation_required" ? <p>Contact support to verify this payment before continuing.</p> :
          <div className="booking-management__actions">
            <button className="booking-management__button booking-management__action" disabled={disabled} onClick={() => handleDraft(false)}>
              {complaint.status === "draft" ? "Pay and submit dispute" : "Resume dispute checkout"}
            </button>
            {complaint.status === "draft" && <button className="booking-management__button" disabled={disabled}
              onClick={() => handleDraft(true)}>Discard draft</button>}
          </div>}
      </>}
    </section>}
  </div>;
}
