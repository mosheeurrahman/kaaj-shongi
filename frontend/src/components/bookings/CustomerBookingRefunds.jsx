import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { getBookingRefundRequests, requestBookingRefund } from "../../services/paymentService.js";
import { formatBookingTime, formatPaymentAmount } from "../../utils/bookingFormatting.js";
import { isActiveRefundStatus, refundStatusLabel } from "../../utils/refundStatus.js";
import BookingRequestError from "./BookingRequestError.jsx";
import "./CustomerBookingRefunds.css";

function CustomerRefundRecord({ request }) {
  return (
    <li className="booking-refunds__item">
      <div className="booking-refunds__heading">
        <strong>{refundStatusLabel(request.status)}</strong>
        <time dateTime={request.created_at}>{formatBookingTime(request.created_at)}</time>
      </div>
      <p>Requested amount {formatPaymentAmount(request.amount_poisha)}</p>
      <p className="booking-refunds__reason">{request.reason}</p>
      {request.review_note && <p className="booking-refunds__reason"><strong>Admin note</strong> {request.review_note}</p>}
      {request.status === "approved" && <p>An administrator approved this request. Stripe processing is next.</p>}
      {request.status === "failed" && <p>Stripe could not complete this refund. An administrator can retry it.</p>}
    </li>
  );
}

export default function CustomerBookingRefunds({ summary, accessToken, onPaymentRefresh }) {
  const bookingId = summary.booking_id;
  const labelId = useId();
  const reasonId = useId();
  const submitting = useRef(false);
  const [showForm, setShowForm] = useState(false);
  const [reason, setReason] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [notice, setNotice] = useState("");
  const [formError, setFormError] = useState("");
  const load = useCallback((signal) => getBookingRefundRequests(bookingId, signal), [bookingId]);
  const { data, error, isLoading, retry } = useBookingRequest(load, {
    refreshKey: accessToken, keepData: true,
  });
  const requests = data ?? [];
  const hasActiveRequest = requests.some((request) => isActiveRefundStatus(request.status));
  const hasRefundedRequest = requests.some((request) => request.status === "succeeded");
  const canRequest = data && !error && !hasActiveRequest && !hasRefundedRequest
    && summary.payment_status === "paid" && summary.booking_status === "completed";

  useEffect(() => {
    if (!hasActiveRequest || isLoading || error || isSaving) return;
    const timer = window.setTimeout(retry, 15000);
    return () => window.clearTimeout(timer);
  }, [hasActiveRequest, isLoading, error, isSaving, retry]);

  useEffect(() => {
    if (hasRefundedRequest && summary.payment_status === "paid") onPaymentRefresh();
  }, [hasRefundedRequest, summary.payment_status, onPaymentRefresh]);

  async function submitRequest(event) {
    event.preventDefault();
    if (submitting.current || !canRequest || isLoading) return;
    const note = reason.trim();
    if (!note) {
      setFormError("Enter a reason for your refund request.");
      return;
    }

    submitting.current = true;
    setIsSaving(true);
    setFormError("");
    setNotice("");
    try {
      await requestBookingRefund(bookingId, note);
      setShowForm(false);
      setReason("");
      setNotice("Refund request received.");
      retry();
    } catch (requestError) {
      setFormError(requestError.message || "Could not submit the refund request.");
    } finally {
      submitting.current = false;
      setIsSaving(false);
    }
  }

  return (
    <section className="booking-details-card booking-refunds" aria-labelledby={labelId}>
      <div className="booking-refunds__heading">
        <h2 id={labelId}>Refunds</h2>
        <button className="booking-management__button" type="button" disabled={isLoading || isSaving}
          onClick={() => { retry(); onPaymentRefresh(); }}>
          Refresh refunds
        </button>
      </div>
      {notice && <p role="status">{notice}</p>}
      {isLoading && !data && <p role="status">Loading refund requests…</p>}
      {error && <BookingRequestError error={error} fallback="Could not load refund requests." onRetry={retry} />}
      {!error && requests.length > 0 && (
        <ul className="booking-refunds__list">
          {requests.map((request) => <CustomerRefundRecord key={request.id} request={request} />)}
        </ul>
      )}
      {canRequest && !showForm && (
        <button className="booking-management__button" type="button" disabled={isLoading || isSaving}
          onClick={() => setShowForm(true)}>
          Request a refund
        </button>
      )}
      {canRequest && showForm && (
        <form onSubmit={submitRequest} className="booking-refunds__form">
          <p>Request a full refund of <strong>{formatPaymentAmount(summary.total_amount_poisha)}</strong>. An administrator will review your request.</p>
          <div className="booking-details-field">
            <label htmlFor={reasonId}>Refund reason</label>
            <textarea id={reasonId} rows={3} required maxLength={1000} value={reason} disabled={isSaving}
              onChange={(event) => setReason(event.target.value)} />
          </div>
          {formError && <p className="booking-details-error" role="alert">{formError}</p>}
          <div className="booking-refunds__actions">
            <button className="booking-management__button" type="submit" disabled={isSaving || isLoading}>Submit refund request</button>
            <button className="booking-management__button" type="button" disabled={isSaving}
              onClick={() => { setShowForm(false); setFormError(""); }}>Back</button>
          </div>
        </form>
      )}
      {data && !error && requests.length === 0 && !canRequest && <p>No refund requests have been recorded for this booking.</p>}
    </section>
  );
}
