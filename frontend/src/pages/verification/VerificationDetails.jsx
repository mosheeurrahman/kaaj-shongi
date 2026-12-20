import BookingStatus from "../../components/bookings/BookingStatus.jsx";
import { useCallback, useEffect, useRef, useState } from "react";
import VerifiedBadge from "../../components/VerifiedBadge.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { documents } from "../../services/verificationService.js";
import { bookingStatusLabel as label, formatBookingTime as time, formatPaymentAmount } from "../../utils/bookingFormatting.js";
import "../../components/bookings/BookingActions.css";
import "../../layouts/AdminPages.css";
import "./Verification.css";

const fields = {
  name: "Full name", phone_no: "Phone number", email: "Email", bio: "Biography", address: "Address",
  latitude: "Location latitude", longitude: "Location longitude", profile_pic_path: "Profile photo",
};

export function Eligibility({ eligibility }) {
  const { completed_jobs, average_rating, review_count, missing_fields } = eligibility;
  return <ul className="verification-checklist">
    <li><strong>{completed_jobs} / 5</strong> completed and paid jobs</li>
    <li><strong>{review_count ? average_rating.toLocaleString("en-BD", { maximumFractionDigits: 3 }) : "Unrated"}</strong> from {review_count} reviews · Minimum 4.0 stars</li>
    <li>{missing_fields.length
      ? <>Missing profile information · <strong>{missing_fields.map((field) => fields[field] ?? field.replaceAll("_", " ")).join(", ")}</strong></>
      : "Profile complete"}</li>
  </ul>;
}

function DocumentImage({ blob, name }) {
  const image = useRef(null);
  useEffect(() => {
    const url = URL.createObjectURL(blob);
    image.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [blob]);
  return <img className="verification-document" ref={image} alt={name} />;
}

function DocumentPreview({ applicationId, kind, fetchDocument }) {
  const [open, setOpen] = useState(false);
  const load = useCallback((signal) => fetchDocument(applicationId, kind, signal), [applicationId, kind, fetchDocument]);
  const request = useBookingRequest(open ? load : null);
  const name = documents[kind] ?? kind;
  return <div>
    <button type="button" className="admin-button" aria-expanded={open} onClick={() => setOpen(!open)}>
      {open ? "Hide" : "View"} {name.toLowerCase()}
    </button>
    {request.isLoading && <p role="status">Loading private document…</p>}
    {request.error && <p role="alert">Could not open this document. <button className="admin-button" onClick={request.retry}>Retry</button></p>}
    {open && request.data && <DocumentImage blob={request.data} name={name} />}
  </div>;
}

export function ApplicationDetails({ application, fetchDocument }) {
  return <div className="verification-stack">
    <p>Application reference · {application.id}</p>
    <h4>Eligibility at submission</h4>
    <Eligibility eligibility={application.eligibility} />
    <h4>Private documents</h4>
    {application.documents.map((kind) => <DocumentPreview key={kind} kind={kind}
      applicationId={application.id} fetchDocument={fetchDocument} />)}
    <h4>Application timeline</h4>
    <ol className="verification-checklist">
      {application.history.map((entry, i) => <li key={i}>
        <strong>{label(entry.status)}</strong> · {time(entry.at)}
        {entry.admin_id && <p>Reviewed by administrator · {entry.admin_id}</p>}
        {entry.reason && <p>{entry.reason}</p>}
      </li>)}
    </ol>
  </div>;
}

export function ApplicationHistory({ applications, fetchDocument }) {
  return <section className="admin-panel verification-stack">
    <h3>Application history</h3>
    {!applications.length && <p>You have no applications yet.</p>}
    {applications.map((application) => <details key={application.id}>
      <summary><BookingStatus status={application.status} /> · {time(application.submitted_at)}</summary>
      <ApplicationDetails application={application} fetchDocument={fetchDocument} />
    </details>)}
  </section>;
}

export function BadgeStatus({ status }) {
  return <>
    <h3>{status.profile.name} {status.is_verified && <VerifiedBadge />}</h3>
    <p>{status.is_verified ? `Badge active until ${time(status.valid_until)}` : "No active verified badge"}</p>
  </>;
}

export function PaymentHistory({ subscriptions }) {
  return <section className="admin-panel verification-stack">
    <h3>Subscription payments</h3>
    {!subscriptions.length && <p>No subscription payments yet.</p>}
    {subscriptions.map((item) => <details key={item.id}>
      <summary>{item.status === "review" ? "Requires administrator review" : label(item.status)}
        {" · "}{formatPaymentAmount(item.amount_poisha)} · {time(item.created_at)}</summary>
      {item.last_error && <p>{item.last_error}</p>}
      {item.paid_at && <p>Confirmed {time(item.paid_at)}</p>}
      {item.valid_from && <p>Term from {time(item.valid_from)} to {time(item.valid_until)}</p>}
      <p>Application reference · {item.verification_id}</p>
      <p>Subscription reference · {item.id}</p>
      {item.stripe_checkout_session_id && <p>Checkout · {item.stripe_checkout_session_id}</p>}
      {item.stripe_payment_intent_id && <p>Payment · {item.stripe_payment_intent_id}</p>}
      {item.history?.length > 0 && <ol className="verification-checklist">
        {item.history.map((event, index) => <li key={index}>
          {label(event.status)} · {time(event.at)} {event.error}
        </li>)}
      </ol>}
    </details>)}
  </section>;
}
