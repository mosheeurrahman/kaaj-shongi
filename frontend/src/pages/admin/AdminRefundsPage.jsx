import { useCallback, useId, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { getAdminRefundRequests, processAdminRefundRequest, reviewAdminRefundRequest } from "../../services/adminService.js";
import { formatBookingTime, formatPaymentAmount } from "../../utils/bookingFormatting.js";
import { refundStatusLabel, refundStatusLabels } from "../../utils/refundStatus.js";
import "./AdminRefundsPage.css";

const pageSize = 10;
const maximumPage = 1_000_000;

function AdminRefundCard({ request, refreshing, onResult, onReload }) {
  const noteId = useId();
  const submitting = useRef(false);
  const [note, setNote] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState("");
  const amount = formatPaymentAmount(request.amount_poisha);
  const disabled = isSaving || refreshing;
  const canProcess = request.status === "approved" || request.status === "failed" || request.status === "processing";

  async function saveRefund(send) {
    if (disabled || submitting.current) return;
    submitting.current = true;
    setIsSaving(true);
    setError("");
    try {
      const updated = await send();
      setConfirming(false);
      onResult(updated);
    } catch (requestError) {
      setError(requestError.message || "Could not update this refund request.");
      // A timeout can occur after the backend has saved a processing attempt.
      onReload();
    } finally {
      submitting.current = false;
      setIsSaving(false);
    }
  }

  function handleReview(event) {
    event.preventDefault();
    const decision = event.nativeEvent.submitter?.value;
    if (decision !== "approve" && decision !== "reject") return;
    saveRefund(() => reviewAdminRefundRequest(request.id, decision, note.trim() || null));
  }

  let processLabel = "Process Sandbox refund";
  if (request.status === "failed") processLabel = "Retry Sandbox refund";
  if (request.status === "processing") processLabel = "Check or retry with Stripe";

  return (
    <li className="admin-refund-card">
      <div className="admin-page__heading">
        <div>
          <h3>{amount}</h3>
          <time dateTime={request.created_at}>{formatBookingTime(request.created_at)}</time>
        </div>
        <span className="admin-refund-card__status" data-status={request.status}>{refundStatusLabel(request.status)}</span>
      </div>
      <dl className="admin-refund-card__facts">
        <div><dt>Booking ID</dt><dd>{request.booking_id}</dd></div>
        <div><dt>Request ID</dt><dd>{request.id}</dd></div>
      </dl>
      <p className="admin-refund-card__reason"><strong>Reason</strong> {request.reason}</p>
      {request.review_note && <p className="admin-refund-card__reason"><strong>Admin note</strong> {request.review_note}</p>}
      {error && <p className="admin-feedback admin-feedback--error" role="alert">{error}</p>}
      {isSaving && <p role="status">Updating refund request…</p>}

      {request.status === "pending" && (
        <details className="admin-refund-card__review">
          <summary>Review request</summary>
          <form onSubmit={handleReview}>
            <label htmlFor={noteId}>Optional note for the customer</label>
            <textarea id={noteId} rows={3} maxLength={1000} value={note} disabled={disabled}
              onChange={(event) => setNote(event.target.value)} />
            <div className="admin-refund-card__actions">
              <button className="admin-button admin-button--primary" type="submit" value="approve" disabled={disabled}>Approve</button>
              <button className="admin-button" type="submit" value="reject" disabled={disabled}>Reject</button>
            </div>
          </form>
        </details>
      )}

      {canProcess && !confirming && (
        <button className="admin-button" type="button" disabled={disabled} onClick={() => setConfirming(true)}>
          {processLabel}
        </button>
      )}
      {canProcess && confirming && (
        <div className="admin-refund-card__confirmation">
          <p>Send this {amount} refund request to Stripe Sandbox.</p>
          <div className="admin-refund-card__actions">
            <button className="admin-button admin-button--primary" type="button" disabled={disabled}
              onClick={() => saveRefund(() => processAdminRefundRequest(request.id))}>Confirm Stripe action</button>
            <button className="admin-button" type="button" disabled={isSaving} onClick={() => setConfirming(false)}>Back</button>
          </div>
        </div>
      )}
    </li>
  );
}

export default function AdminRefundsPage() {
  const [params, setParams] = useSearchParams();
  const [notice, setNotice] = useState(null);
  const selectedStatus = params.get("status");
  let status = "";
  if (Object.hasOwn(refundStatusLabels, selectedStatus)) status = selectedStatus;
  const requestedPage = Number(params.get("page"));
  let page = 1;
  if (Number.isInteger(requestedPage) && requestedPage >= 1 && requestedPage <= maximumPage) page = requestedPage;
  const load = useCallback((signal) => getAdminRefundRequests({ page, limit: pageSize, status }, signal), [page, status]);
  const { data, error, isLoading, retry } = useBookingRequest(load, { keepData: true });
  const requests = data?.items ?? [];

  function navigate(nextStatus, nextPage) {
    const next = new URLSearchParams();
    if (nextStatus) next.set("status", nextStatus);
    if (nextPage > 1) next.set("page", nextPage);
    setNotice(null);
    setParams(next);
  }

  function handleResult(request) {
    let tone = "";
    if (request.status === "failed") tone = "admin-feedback--error";
    if (request.status === "approved" || request.status === "succeeded") tone = "admin-feedback--success";
    setNotice({ message: `Refund request updated. ${refundStatusLabel(request.status)}.`, tone });
    retry();
  }

  return (
    <section className="admin-page admin-refunds" aria-labelledby="admin-refunds-title">
      <div className="admin-page__heading">
        <h2 id="admin-refunds-title">Refunds</h2>
        <button className="admin-button" type="button" onClick={retry} disabled={isLoading}>Refresh</button>
      </div>
      {notice && <p className={`admin-feedback ${notice.tone}`} role="status">{notice.message}</p>}
      <section className="admin-panel" aria-labelledby="admin-refund-queue">
        <div className="admin-page__heading">
          <h3 id="admin-refund-queue">Refund requests</h3>
          <label className="admin-refunds__filter">
            Status
            <select value={status} onChange={(event) => navigate(event.target.value, 1)}>
              <option value="">All</option>
              {Object.entries(refundStatusLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
        </div>
        {isLoading && <p className="admin-feedback" role="status">Loading refund requests…</p>}
        {error && <p className="admin-feedback admin-feedback--error" role="alert">Could not load refund requests.</p>}
        {data && !error && requests.length === 0 && <p>No refund requests on this page.</p>}
        {!error && requests.length > 0 && (
          <ul className="admin-refunds__list">
            {requests.map((request) => <AdminRefundCard key={request.id} request={request}
              refreshing={isLoading} onResult={handleResult} onReload={retry} />)}
          </ul>
        )}
        {(page > 1 || data?.has_more) && (
          <nav className="admin-refund-card__actions" aria-label="Refund request pages">
            <button className="admin-button" type="button" disabled={page === 1} onClick={() => navigate(status, page - 1)}>Previous</button>
            <span>Page {page}</span>
            <button className="admin-button" type="button" disabled={!data?.has_more || isLoading || page === maximumPage}
              onClick={() => navigate(status, page + 1)}>Next</button>
          </nav>
        )}
      </section>
    </section>
  );
}
