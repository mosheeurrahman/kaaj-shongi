import BookingStatus from "../../components/bookings/BookingStatus.jsx";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth.js";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { getCheckoutReturnState } from "../../routes/bookingPaths.js";
import {
  applyForVerification, cancelSubscription, checkSubscription, documents, getVerification,
  getVerificationDocument, startSubscriptionCheckout,
} from "../../services/verificationService.js";
import { formatBookingTime } from "../../utils/bookingFormatting.js";
import { ApplicationHistory, BadgeStatus, Eligibility, PaymentHistory } from "./VerificationDetails.jsx";

const acceptedTypes = ["image/jpeg", "image/png", "image/webp"];

function ApplicationForm({ resubmit, onUpdated, refreshing }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    for (const [kind, file] of data) {
      if (!file.name && kind === "trade_license") {
        data.delete(kind);
      } else if (!acceptedTypes.includes(file.type) || !file.size || file.size > 5 * 1024 * 1024) {
        setError(`${documents[kind]} must be a non-empty JPEG, PNG or WebP image up to 5 MiB.`);
        return;
      }
    }
    setBusy(true);
    setError("");
    try {
      await applyForVerification(data);
      onUpdated();
    } catch (failure) {
      setError(failure.message || "Application could not be submitted.");
      if (failure.status === 409) onUpdated();
    } finally {
      setBusy(false);
    }
  }

  return <form className="admin-panel verification-stack" onSubmit={submit}>
    <h3>{resubmit ? "Resubmit documents" : "Apply for verification"}</h3>
    <p>Upload one JPEG, PNG or WebP image per document, up to 5 MiB and 25 megapixels. Only you and authorized administrators can view them.</p>
    {Object.entries(documents).map(([kind, name]) => <label key={kind}>
      {name}{kind === "trade_license" ? " (optional)" : " (required)"}
      <input name={kind} type="file" accept={acceptedTypes.join(",")} required={kind !== "trade_license"} disabled={busy} />
    </label>)}
    {error && <p role="alert" className="admin-feedback admin-feedback--error">{error}</p>}
    <button className="admin-button admin-button--primary" disabled={busy || refreshing}>
      {busy ? "Submitting…" : resubmit ? "Resubmit application" : "Submit application"}
    </button>
  </form>;
}

function Subscription({ status, approved, refresh, refreshing }) {
  const { search } = useLocation();
  const returned = getCheckoutReturnState(search);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const checked = useRef(false);
  const inFlight = useRef(false);
  const latest = status.subscriptions[0];
  const paymentId = latest?.id;
  const activeApplication = status.applications[0]?.id;
  const currentPayment = latest?.verification_id === activeApplication;
  const pending = latest?.status === "pending";
  const renewal = status.subscriptions.some((item) => item.verification_id === activeApplication && item.status === "paid");
  const review = status.subscriptions.some((item) => item.verification_id === activeApplication && item.status === "review");

  const update = useCallback(async (action) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      if (action === "checkout") {
        const session = await startSubscriptionCheckout();
        const url = new URL(session.checkout_url);
        if (url.origin !== "https://checkout.stripe.com") throw new Error("Unexpected checkout address.");
        window.location.assign(url.href);
        return;
      }
      if (action === "cancel") await cancelSubscription(paymentId);
      else await checkSubscription(paymentId);
    } catch (failure) {
      setError(failure.message || "Could not confirm checkout. Check payment status before trying again.");
    }
    refresh();
    inFlight.current = false;
    setBusy(false);
  }, [paymentId, refresh]);

  useEffect(() => {
    function restore(event) {
      if (event.persisted) {
        inFlight.current = false;
        setBusy(false);
        refresh();
      }
    }
    window.addEventListener("pageshow", restore);
    return () => window.removeEventListener("pageshow", restore);
  }, [refresh]);

  useEffect(() => {
    if (checked.current || returned !== "returned" || !pending) return;
    const timer = window.setTimeout(() => {
      checked.current = true;
      update("check");
    }, 500);
    return () => window.clearTimeout(timer);
  }, [returned, pending, update]);

  return <section className="admin-panel verification-stack">
    <h3>Verified subscription</h3>
    <strong>BDT 200 for 30 days</strong>
    <p>One-time Stripe Sandbox payment. Renew manually without resubmitting documents while approval remains valid.</p>
    {!approved && <p>Administrator approval is required before you can subscribe.</p>}
    {approved && status.is_verified && <p>Renewing now adds 30 days to your current term.</p>}
    {currentPayment && latest?.status === "paid" && <p role="status">
      Payment confirmed {formatBookingTime(latest.paid_at)}. {approved && !status.is_verified && "Your paid term has ended."}
    </p>}
    {review && <p role="alert">This payment requires administrator review. Contact support before paying again.</p>}
    {currentPayment && ["failed", "expired", "cancelled"].includes(latest?.status) &&
      <p role="status">Checkout {latest.status}. {latest.last_error}</p>}
    {pending && <p role="status">{returned === "cancelled"
      ? "You left Stripe. Resume or cancel this checkout below."
      : "Payment confirmation is pending. Check Stripe status before retrying."}</p>}
    {pending && latest.last_error && <p role="alert">{latest.last_error}</p>}
    {error && <p className="admin-feedback admin-feedback--error" role="alert">{error}</p>}
    <div className="booking-management__actions">
      {approved && !review && (!pending || currentPayment) && <button className="admin-button admin-button--primary" disabled={busy || refreshing}
        onClick={() => update("checkout")}>{pending ? "Resume checkout" : renewal ? "Renew" : "Subscribe"}</button>}
      {pending && <>
        <button className="admin-button" disabled={busy || refreshing} onClick={() => update("check")}>Check payment</button>
        <button className="admin-button" disabled={busy || refreshing} onClick={() => update("cancel")}>Cancel checkout</button>
      </>}
    </div>
    {busy && <p role="status">Contacting Stripe…</p>}
  </section>;
}

export default function ProviderVerificationPage() {
  const { accessToken } = useAuth();
  const request = useBookingRequest(getVerification, {
    refreshKey: accessToken, refreshIntervalMs: 30000, keepData: true,
  });
  const status = request.data;
  const current = status?.applications[0];
  const approved = current?.status === "approved";
  const canApply = !current || ["rejected", "revoked"].includes(current.status);
  const refresh = request.retry;
  const expires = status?.is_verified && status.valid_until;

  useEffect(() => {
    if (!expires) return;
    const delay = Date.parse(expires) - Date.now();
    if (!(delay > 0 && delay < 2147483000)) return;
    const timer = window.setTimeout(refresh, delay + 250);
    return () => window.clearTimeout(timer);
  }, [expires, refresh]);

  useEffect(() => {
    window.addEventListener("focus", refresh);
    return () => {
      window.removeEventListener("focus", refresh);
    };
  }, [refresh]);

  return <section className="admin-page verification-page">
    <div className="admin-page__heading">
      <h1>Provider verification</h1>
      <button className="admin-button" disabled={request.isLoading} onClick={refresh}>Refresh status</button>
    </div>
    {request.isLoading && <p role="status">Checking verification…</p>}
    {request.error && <p role="alert" className="admin-feedback admin-feedback--error">{request.error.message}</p>}
    {status && !request.error && <>
      <div className="verification-grid">
        <section className="admin-panel verification-stack">
          <BadgeStatus status={status} />
          <strong>Application · {current ? <BookingStatus status={current.status} /> : "Not submitted"}</strong>
          {current?.reason && <p>{current.reason}</p>}
          {current?.status === "pending" && <p>Your application is awaiting administrator review.</p>}
          {approved && !status.is_verified && <p>Approval stays valid until revoked. A paid, active subscription enables the badge.</p>}
        </section>
        <Subscription status={status} approved={approved} refresh={refresh} refreshing={request.isLoading} />
      </div>
      <div className="verification-grid">
        <section className="admin-panel verification-stack">
          <h3>Eligibility checklist</h3>
          <strong>{status.eligibility.eligible ? "Requirements met" : "Requirements incomplete"}</strong>
          <Eligibility eligibility={status.eligibility} />
          <p>Identity document and professional or training certificate required when applying.</p>
          {canApply && !status.eligibility.eligible && <p>Meet all requirements before submitting an application.</p>}
          <Link className="admin-button" to="/provider/profile">Update profile</Link>
        </section>
        {canApply && status.eligibility.eligible && <ApplicationForm resubmit={Boolean(current)} onUpdated={refresh} refreshing={request.isLoading} />}
      </div>
      <div className="verification-grid">
        <ApplicationHistory applications={status.applications} fetchDocument={getVerificationDocument} />
        <PaymentHistory subscriptions={status.subscriptions} />
      </div>
    </>}
  </section>;
}
