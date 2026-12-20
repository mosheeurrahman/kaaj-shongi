import BookingStatus from "../../components/bookings/BookingStatus.jsx";
import { useCallback, useState } from "react";
import { useSearchParams } from "react-router-dom";
import BookingConfirmationDialog from "../../components/bookings/BookingConfirmationDialog.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import {
  getAdminVerifications, getAdminVerification, getAdminVerificationDocument, reviewVerification,
} from "../../services/adminService.js";
import { bookingStatusLabel as label, formatBookingTime } from "../../utils/bookingFormatting.js";
import { ApplicationDetails, BadgeStatus, PaymentHistory } from "../verification/VerificationDetails.jsx";

const statuses = ["pending", "approved", "rejected", "revoked"];

function RequestState({ request }) {
  if (request.isLoading) return <p role="status">Loading verification records…</p>;
  if (!request.error) return null;
  return <div className="admin-feedback admin-feedback--error" role="alert">
    <p>{request.error.message || "Could not load verification records."}</p>
    <button className="admin-button" onClick={request.retry}>Retry</button>
  </div>;
}

function DecisionDialog({ action, onClose, onUpdated, application }) {
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const required = action.name !== "approve";
  const canSave = !busy && (!required || Boolean(reason.trim())) && !reason.includes("\0");

  async function submit(event) {
    event.preventDefault();
    if (!canSave) return;
    setError("");
    setBusy(true);
    try {
      await reviewVerification(application.id, action.name, reason.trim());
      onUpdated();
    } catch (failure) {
      setError(failure.message || "Could not confirm this decision. Refresh the application before retrying.");
    } finally {
      setBusy(false);
    }
  }

  return <BookingConfirmationDialog title={`${label(action.name)} verification?`} trigger={action.trigger}
    onSubmit={submit} onClose={onClose} closeLabel="Cancel" busy={busy}
    actions={<button className="admin-button admin-button--primary" disabled={!canSave}>
      {busy ? "Saving…" : label(action.name)}
    </button>}>
    {action.name === "approve" && <p>The provider still needs an active paid subscription to display the verified badge.</p>}
    {action.name === "reject" && <p>The provider can correct the application and resubmit.</p>}
    {action.name === "revoke" && <p>The badge and ranking benefit will end immediately. A refund will not be issued automatically.</p>}
    <label className="booking-management__reason">
      Explanation visible to the provider {required ? "(required)" : "(optional)"}
      <textarea rows={5} maxLength={1000} value={reason} required={required} disabled={busy}
        onChange={(event) => setReason(event.target.value)} />
    </label>
    {error && <p className="admin-feedback admin-feedback--error" role="alert">{error}</p>}
  </BookingConfirmationDialog>;
}

function Review({ id, back }) {
  const load = useCallback((signal) => getAdminVerification(id, signal), [id]);
  const request = useBookingRequest(load, { refreshIntervalMs: 30000 });
  const [action, setAction] = useState(null);
  const [saved, setSaved] = useState(false);
  const { profile, application, subscriptions } = request.data ?? {};
  const decisions = application?.status === "pending" ? ["approve", "reject"] : application?.status === "approved" ? ["revoke"] : [];

  function onUpdated() {
    setAction(null);
    setSaved(true);
    request.retry();
  }

  return <section className="admin-page verification-page">
    <div className="admin-page__heading">
      <button className="admin-button" onClick={back}>← All applications</button>
      <button className="admin-button" onClick={request.retry} disabled={request.isLoading}>Refresh details</button>
    </div>
    <h2>Verification application</h2>
    {saved && <p className="admin-feedback admin-feedback--success" role="status">Decision recorded.</p>}
    <RequestState request={request} />
    {application && <div className="verification-grid">
      <section className="admin-panel verification-stack">
        <BadgeStatus status={request.data} />
        <p>Provider ID · {profile.id}</p>
        <p>{profile.email} · {profile.phone_no || "Phone unavailable"}</p>
        <p>{profile.address || "Address unavailable"}</p>
        {profile.latitude != null && profile.longitude != null && <p>Coordinates · {profile.latitude}, {profile.longitude}</p>}
        <p>{profile.bio || "No biography provided."}</p>
        <ApplicationDetails application={application} fetchDocument={getAdminVerificationDocument} />
      </section>
      <div className="verification-stack">
        <section className="admin-panel verification-stack">
          <h3><BookingStatus status={application.status} /></h3>
          <p>Submitted {formatBookingTime(application.submitted_at)}</p>
          {application.reviewed_at && <p>Reviewed {formatBookingTime(application.reviewed_at)}</p>}
          {application.reason && <p>{application.reason}</p>}
          <div className="booking-management__actions">
            {decisions.map((name) => <button key={name}
              className={name === "approve" ? "admin-button admin-button--primary" : "admin-button"}
              onClick={(event) => setAction({ name, trigger: event.currentTarget })}>{label(name)}</button>)}
          </div>
          {action && <DecisionDialog application={application} action={action} onClose={() => setAction(null)} onUpdated={onUpdated} />}
        </section>
        {subscriptions.some((item) => item.status === "review") &&
          <p role="alert" className="admin-feedback admin-feedback--error">A subscription payment needs manual reconciliation.</p>}
        <PaymentHistory subscriptions={subscriptions} />
      </div>
    </div>}
  </section>;
}

export default function AdminVerificationsPage() {
  const [params, setParams] = useSearchParams();
  const id = params.get("application");
  const status = statuses.includes(params.get("status")) ? params.get("status") : "";
  const page = Number.isSafeInteger(Number(params.get("page"))) && Number(params.get("page")) > 0 ? Number(params.get("page")) : 1;
  const load = useCallback((signal) => getAdminVerifications({ status, page }, signal), [status, page]);
  const request = useBookingRequest(id ? null : load);
  const data = request.data;

  function navigate(nextStatus, nextPage, application) {
    const next = new URLSearchParams();
    if (nextStatus) next.set("status", nextStatus);
    if (nextPage > 1) next.set("page", nextPage);
    if (application) next.set("application", application);
    setParams(next);
  }

  if (id) return <Review key={id} id={id} back={() => navigate(status, page)} />;

  return <section className="admin-page verification-page">
    <div className="admin-page__heading">
      <h2>Provider verifications</h2>
      <button className="admin-button" disabled={request.isLoading} onClick={request.retry}>Refresh list</button>
    </div>
    {data && <dl className="admin-summary">
      {["total", ...statuses].map((kind) => <div key={kind} data-stat={kind} className="admin-summary__card">
        <dt>{label(kind)}</dt><dd>{data.counts[kind]}</dd>
      </div>)}
    </dl>}
    <section className="admin-panel verification-stack">
      <div className="admin-page__heading">
        <h3>Applications</h3>
        <label>Status
          <select value={status} onChange={(event) => navigate(event.target.value, 1)}>
            <option value="">All statuses</option>
            {statuses.map((kind) => <option value={kind} key={kind}>{label(kind)}</option>)}
          </select>
        </label>
      </div>
      <RequestState request={request} />
      {data && !data.items.length && <p>No applications found.</p>}
      {data?.items.map((item) => <article className="verification-row admin-page__heading" key={item.id}>
        <div>
          <strong>{item.provider_name}</strong>
          <p><BookingStatus status={item.status} /> · {formatBookingTime(item.submitted_at)}</p>
          {item.payment_review && <strong className="admin-feedback--error">Payment needs review</strong>}
          <p>{item.is_verified ? "Provider badge active" : "No active badge"}</p>
        </div>
        <button className="admin-button" onClick={() => navigate(status, page, item.id)}>View application</button>
      </article>)}
      <div className="admin-page__heading">
        <button className="admin-button" disabled={page === 1} onClick={() => navigate(status, page - 1)}>Previous</button>
        <span>Page {page}</span>
        <button className="admin-button" disabled={!data?.has_more} onClick={() => navigate(status, page + 1)}>Next</button>
      </div>
    </section>
  </section>;
}
