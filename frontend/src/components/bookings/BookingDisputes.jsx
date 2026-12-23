import { useId } from "react";
import { disputeResolutionLabel, disputeStatusLabel } from "../../utils/adminDisputes.js";
import { formatBookingTime, formatPaymentAmount } from "../../utils/bookingFormatting.js";
import BookingRequestError from "./BookingRequestError.jsx";
import { DisputeStatus } from "./BookingStatus.jsx";
import ServiceAttachmentCarousel from "./ServiceAttachmentCarousel.jsx";
import "./BookingHistoryTimeline.css";
import "./BookingDisputes.css";

const eventLabels = {
  responded: "Provider responded",
  submitted: "Dispute submitted",
  images_added: "Supporting images added",
  review_started: "Review started",
  review_decided: "Decision recorded",
  rework_started: "Additional work started",
};
const actorLabels = { admin: "Administrator", customer: "Customer", provider: "Provider" };

function DisputeTime({ label, value }) {
  if (!value) return null;
  return <div><dt>{label}</dt><dd><time dateTime={value}>{formatBookingTime(value)}</time></dd></div>;
}

function Dispute({ dispute, onRetry, actions }) {
  return (
    <article className="booking-management__service booking-disputes__item">
      <div className="booking-management__section-heading">
        <h3>Customer dispute</h3>
        <DisputeStatus status={dispute.status} />
      </div>
      <p className="booking-management__history-reason">{dispute.description}</p>
      <dl className="booking-management__facts">
        <DisputeTime label="Submitted" value={dispute.created_at} />
        <DisputeTime label="Response deadline" value={dispute.response_deadline} />
        <DisputeTime label="Responded" value={dispute.provider_responded_at} />
        {dispute.refund_status && <div><dt>Refund</dt><dd>{formatPaymentAmount(dispute.refund_amount_poisha)} · {dispute.refund_status}</dd></div>}
        <DisputeTime label="Review started" value={dispute.review_started_at} />
        <DisputeTime label="Decision recorded" value={dispute.decided_at ?? dispute.resolved_at} />
        {dispute.resolution && <div><dt>Administrative decision</dt><dd>{disputeResolutionLabel(dispute.resolution)}</dd></div>}
        {dispute.resolution_note && <div><dt>Resolution note</dt><dd className="booking-management__history-reason">{dispute.resolution_note}</dd></div>}
      </dl>
      <div>
        <h4>Supporting images</h4>
        <ServiceAttachmentCarousel serviceName="dispute evidence" images={dispute.attachments} onRetry={onRetry} />
      </div>
      <div>
        <h4>Dispute history</h4>
        {dispute.history.length === 0 ? <p>No events recorded.</p> : (
          <ol className="booking-management__timeline">
            {dispute.history.map((entry, index) => (
              <li key={`${entry.at}:${entry.event}:${index}`}>
                <div className="booking-management__section-heading">
                  <strong>{eventLabels[entry.event] ?? "Dispute updated"}</strong>
                  <time dateTime={entry.at}>{formatBookingTime(entry.at)}</time>
                </div>
                <p>{[
                  actorLabels[entry.actor_role],
                  entry.resolution ? disputeResolutionLabel(entry.resolution) : entry.status && disputeStatusLabel(entry.status),
                  entry.attachment_count > 0 && `${entry.attachment_count} ${entry.attachment_count === 1 ? "image" : "images"}`,
                ].filter(Boolean).join(" · ")}</p>
              </li>
            ))}
          </ol>
        )}
      </div>
      {dispute.provider_response && <div>
        <h4>Your private response</h4>
        <p className="booking-management__history-reason">{dispute.provider_response}</p>
        <ServiceAttachmentCarousel serviceName="response" images={dispute.provider_attachments ?? []} onRetry={onRetry} />
      </div>}
      {actions}
    </article>
  );
}

export default function BookingDisputes({ request, className, actions, renderActions, onRefresh = request.retry }) {
  const headingId = useId();
  const { data, error, isLoading, retry } = request;

  return (
    <section className={`${className} booking-disputes`} aria-labelledby={headingId}>
      <div className="booking-management__section-heading">
        <h2 id={headingId}>Disputes</h2>
        <div className="booking-management__actions">
          {actions}
          {!error && <button type="button" className="booking-management__button" disabled={isLoading} onClick={onRefresh}>
            Refresh disputes
          </button>}
        </div>
      </div>
      {isLoading && <p role="status">Loading disputes…</p>}
      {error && <BookingRequestError error={error} fallback="Could not load disputes." onRetry={retry} />}
      {data?.disputes.length === 0 && <p>No disputes have been recorded for this booking.</p>}
      {data?.disputes.map((dispute) => <Dispute key={dispute.dispute_id} dispute={dispute} onRetry={retry}
        actions={renderActions?.(dispute)} />)}
    </section>
  );
}
