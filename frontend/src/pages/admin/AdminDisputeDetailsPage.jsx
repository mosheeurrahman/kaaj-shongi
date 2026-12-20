import { useCurrentTime } from "../../hooks/useCurrentTime.js";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { AdminRequestStatus } from "../../components/admin/AdminDisputeComponents.jsx";
import { DisputeStatus } from "../../components/bookings/BookingStatus.jsx";
import ServiceAttachmentCarousel from "../../components/bookings/ServiceAttachmentCarousel.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { getAdminDispute, resolveAdminDispute, startAdminDisputeReview } from "../../services/adminService.js";
import { disputeResolutionLabel, settlementOptions, disputeStatusLabel } from "../../utils/adminDisputes.js";
import { formatBookingTime, formatPaymentAmount } from "../../utils/bookingFormatting.js";
import "../../components/bookings/BookingActions.css";
import "./AdminDisputeDetailsPage.css";

const eventLabels = {
  responded: "Provider responded",
  submitted: "Dispute submitted",
  images_added: "Supporting images added",
  review_started: "Review started",
  review_decided: "Decision recorded",
  rework_started: "Additional work started",
};

const actorLabels = { admin: "Administrator", customer: "Customer", provider: "Provider" };

function EvidenceGallery({ dispute, retry }) {
  return (
    <section className="admin-panel admin-dispute-details__section" aria-labelledby="admin-evidence-title">
      <h3 id="admin-evidence-title">Supporting images</h3>
      <ServiceAttachmentCarousel serviceName="dispute evidence" images={dispute.attachments} onRetry={retry} />
    </section>
  );
}

function DisputeHistory({ history }) {
  return (
    <section className="admin-panel admin-dispute-details__section" aria-labelledby="admin-history-title">
      <h3 id="admin-history-title">Dispute history</h3>
      {history.length === 0 ? <p>No history recorded.</p> : (
        <ol className="admin-dispute-details__history">
          {history.map((entry, index) => (
            <li key={`${entry.at}:${entry.event}:${index}`}>
              <div>
                <strong>{eventLabels[entry.event] ?? "Dispute updated"}</strong>
                <time dateTime={entry.at}>{formatBookingTime(entry.at)}</time>
              </div>
              <p>
                {[
                  actorLabels[entry.actor_role],
                  entry.resolution ? disputeResolutionLabel(entry.resolution) : entry.status && disputeStatusLabel(entry.status),
                  entry.attachment_count > 0 && `${entry.attachment_count} ${entry.attachment_count === 1 ? "image" : "images"}`,
                ].filter(Boolean).join(" · ")}
              </p>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function ResolutionDialog({ decision, pending, onCancel, onConfirm }) {
  const dialogRef = useRef(null);
  const cancelRef = useRef(null);
  const titleId = useId();
  const label = disputeResolutionLabel(decision.resolution);

  useEffect(() => {
    const dialog = dialogRef.current;
    dialog.showModal();
    cancelRef.current?.focus();
    return () => dialog.close();
  }, []);

  return (
    <dialog
      ref={dialogRef}
      className="booking-management__dialog"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        if (!pending) onCancel();
      }}
    >
      <form onSubmit={(event) => { event.preventDefault(); onConfirm(); }}>
        <h2 id={titleId}>{label}?</h2>
        <p>This decision is final. {decision.resolution !== "no_refund" &&
          `Stripe will be asked to refund ${decision.amount_poisha ? formatPaymentAmount(decision.amount_poisha) : "the full payment"}.`}</p>
        <div className="booking-management__actions">
          <button ref={cancelRef} className="admin-button" type="button" onClick={onCancel} disabled={pending}>Cancel</button>
          <button className="admin-button admin-button--primary" type="submit" disabled={pending}>
            {pending ? "Saving…" : label}
          </button>
        </div>
      </form>
    </dialog>
  );
}

export default function AdminDisputeDetailsPage() {
  const { disputeId } = useParams();
  return <AdminDisputeDetails key={disputeId} disputeId={disputeId} />;
}

function AdminDisputeDetails({ disputeId }) {
  const now = useCurrentTime();
  const { state } = useLocation();
  const backSearch = typeof state?.listSearch === "string" && state.listSearch.startsWith("?") ? state.listSearch : "";
  const load = useCallback((signal) => getAdminDispute(disputeId, signal), [disputeId]);
  const request = useBookingRequest(load);
  const dispute = request.data;
  const [choice, setChoice] = useState("");
  const [decision, setDecision] = useState(null);
  const [notice, setNotice] = useState(null);
  const [actionState, setActionState] = useState(null);
  const pending = useRef(false);

  async function runAction(action, success) {
    if (pending.current || request.isLoading) return;
    pending.current = true;
    setActionState(action);
    setNotice(null);
    try {
      if (action === "review") await startAdminDisputeReview(disputeId);
      else await resolveAdminDispute(disputeId, decision);
      setNotice({ message: success });
      request.retry();
    } catch (error) {
      if (error.status === 404) {
        request.retry();
      } else {
        setNotice({
          error: true,
          message: error.status === 409 || error.status === 422 || error.status === 403
            ? error.message : "Could not save the dispute action. Please try again.",
        });
        if (error.status === 409) request.retry();
      }
    } finally {
      setDecision(null);
      setChoice("");
      setActionState(null);
      pending.current = false;
    }
  }

  function confirmResolution(event) {
    event.preventDefault();
    if (pending.current || dispute?.status !== "under_review") return;
    const fields = new FormData(event.currentTarget);
    const resolution = fields.get("resolution");
    const resolution_note = fields.get("resolution_note").trim();
    if (!Object.hasOwn(settlementOptions, resolution) || !/[\p{L}\p{N}]/u.test(resolution_note) || resolution_note.includes("\0")) {
      setNotice({ error: true, message: "Choose a resolution and enter a note explaining the decision." });
      return;
    }
    setNotice(null);
    const amount = fields.get("amount");
    if (resolution === "partial_refund") {
      const [whole, fraction = ""] = amount.split(".");
      const poisha = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
      if (!/^\d+(?:\.\d{1,2})?$/.test(amount) || !Number.isSafeInteger(poisha) || poisha <= 0
          || poisha > dispute.partial_limit_poisha || poisha >= dispute.total_amount_poisha) {
        setNotice({ error: true, message: "Enter a valid partial amount within the provider net." });
        return;
      }
      setDecision({ resolution, resolution_note, amount_poisha: poisha });
    } else setDecision({ resolution, resolution_note });
  }

  const resolutionSuccess = decision?.resolution === "no_refund" ? "Settlement complete." : "Final decision saved. Check the refund status below.";

  return (
    <section className="admin-page admin-dispute-details" aria-labelledby="admin-dispute-title">
      <div className="admin-dispute-details__top">
        <Link className="admin-dispute-details__back" to={`/admin/disputes${backSearch}`}>← Back to disputes</Link>
        <div className="admin-page__heading">
          <h2 id="admin-dispute-title">Dispute details</h2>
          {dispute && <DisputeStatus status={dispute.status} />}
        </div>
      </div>

      {notice && (
        <p
          role={notice.error ? "alert" : "status"}
          className={`admin-feedback ${notice.error ? "admin-feedback--error" : "admin-feedback--success"}`}
        >
          {notice.message}
        </p>
      )}
      <AdminRequestStatus request={request} loading="Loading dispute details…" fallback="Could not load this dispute." />

      {dispute && (
        <div className="admin-dispute-details__grid">
          <div className="admin-dispute-details__column">
            <section className="admin-panel admin-dispute-details__section" aria-labelledby="admin-description-title">
              <h3 id="admin-description-title">Description</h3>
              <p className="admin-dispute-details__long-text">{dispute.description}</p>
              {(dispute.service_name || dispute.customer_name || dispute.provider_name) && (
                <dl className="admin-dispute-details__metadata">
                  {dispute.service_name && <div><dt>Service</dt><dd>{dispute.service_name}</dd></div>}
                  {dispute.customer_name && <div><dt>Customer</dt><dd>{dispute.customer_name}</dd></div>}
                  {dispute.provider_name && <div><dt>Provider</dt><dd>{dispute.provider_name}</dd></div>}
                </dl>
              )}
            </section>
            <EvidenceGallery dispute={dispute} retry={request.retry} />
            <section className="admin-panel admin-dispute-details__section">
              <h3>Private provider response</h3>
              <p className="admin-dispute-details__long-text">{dispute.provider_response || "No response submitted."}</p>
              <ServiceAttachmentCarousel serviceName="provider evidence" images={dispute.provider_attachments ?? []} onRetry={request.retry} />
            </section>
            <DisputeHistory history={dispute.history} />
          </div>
          <div className="admin-dispute-details__column">
            <section className="admin-panel admin-dispute-details__section" aria-labelledby="admin-review-title">
              <h3 id="admin-review-title">Review</h3>
              <dl className="admin-dispute-details__metadata">
                <div><dt>Submitted</dt><dd><time dateTime={dispute.created_at}>{formatBookingTime(dispute.created_at)}</time></dd></div>
                {dispute.review_started_at && (
                  <div><dt>Review started</dt><dd><time dateTime={dispute.review_started_at}>{formatBookingTime(dispute.review_started_at)}</time></dd></div>
                )}
                {dispute.decided_at && <div><dt>Decision recorded</dt><dd>{formatBookingTime(dispute.decided_at)}</dd></div>}
                {dispute.resolved_at && (
                  <div><dt>Resolved</dt><dd><time dateTime={dispute.resolved_at}>{formatBookingTime(dispute.resolved_at)}</time></dd></div>
                )}
              </dl>
              {dispute.response_deadline && <p>Response deadline · {formatBookingTime(dispute.response_deadline)}</p>}
              {dispute.total_amount_poisha != null && <p>Paid {formatPaymentAmount(dispute.total_amount_poisha)} ·
                Partial refund limit {formatPaymentAmount(dispute.partial_limit_poisha)}</p>}
              {dispute.refund_status && <p>Refund {formatPaymentAmount(dispute.refund_amount_poisha)} · {dispute.refund_status}
                {dispute.refund_status !== "succeeded" && <Link to="/admin/refunds"> Manage refunds</Link>}</p>}
              <button className="admin-button" onClick={request.retry}>Refresh status</button>
              {dispute.response_deadline && (dispute.status === "pending" ||
                (dispute.status === "awaiting_provider_response" && Date.parse(dispute.response_deadline) <= now)) && (
                <button
                  type="button" className="admin-button admin-button--primary" disabled={Boolean(actionState)}
                  onClick={() => runAction("review", "Review started.")}
                >
                  {actionState === "review" ? "Starting review…" : "Start Review"}
                </button>
              )}
              {dispute.response_deadline && dispute.status === "under_review" && (
                <form className="admin-dispute-details__form" onSubmit={confirmResolution}>
                  <label htmlFor="dispute-resolution">Resolution</label>
                  <select id="dispute-resolution" name="resolution" required value={choice} onChange={(event) => setChoice(event.target.value)} disabled={Boolean(actionState)}>
                    <option value="" disabled>Choose a resolution</option>
                    {Object.entries(settlementOptions).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                  </select>
                  {choice === "partial_refund" && <label>Refund amount in BDT
                    <input name="amount" inputMode="decimal" required maxLength={16} />
                  </label>}
                  <label htmlFor="dispute-note">Resolution note visible to both parties</label>
                  <textarea id="dispute-note" name="resolution_note" required rows={4} maxLength={4000} disabled={Boolean(actionState)} />
                  <button className="admin-button admin-button--primary" type="submit" disabled={Boolean(actionState)}>
                    Review decision
                  </button>
                </form>
              )}
              {dispute.resolution && (
                <dl className="admin-dispute-details__metadata">
                  <div><dt>Resolution</dt><dd>{disputeResolutionLabel(dispute.resolution)}</dd></div>
                  {dispute.resolution_note && <div><dt>Resolution note</dt><dd className="admin-dispute-details__long-text">{dispute.resolution_note}</dd></div>}
                </dl>
              )}
            </section>
          </div>
        </div>
      )}
      {decision && (
        <ResolutionDialog
          decision={decision} pending={actionState === "resolve"} onCancel={() => setDecision(null)}
          onConfirm={() => runAction("resolve", resolutionSuccess)}
        />
      )}
    </section>
  );
}
