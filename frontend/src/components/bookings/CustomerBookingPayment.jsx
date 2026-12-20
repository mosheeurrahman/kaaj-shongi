import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { findCustomerInvoiceForBooking } from "../../services/invoiceService.js";
import { cancelCheckout, checkCheckoutStatus, getCheckoutSummary, startCheckout } from "../../services/paymentService.js";
import { formatPaymentAmount } from "../../utils/bookingFormatting.js";
import BookingRequestError from "./BookingRequestError.jsx";
import CustomerBookingRefunds from "./CustomerBookingRefunds.jsx";
import "./CustomerBookingPayment.css";

const maximumStatusChecks = 8;
const checkDelayMs = 3000;

function CheckoutAmounts({ summary }) {
  return (
    <dl className="booking-payment__amounts">
      <div><dt>Service subtotal</dt><dd>{formatPaymentAmount(summary.service_subtotal_poisha)}</dd></div>
      <div><dt>Platform fee</dt><dd>{formatPaymentAmount(summary.platform_fee_poisha)}</dd></div>
      <div><dt>Tax</dt><dd>{formatPaymentAmount(summary.tax_amount_poisha)}</dd></div>
      <div className="booking-payment__total">
        <dt>Total</dt><dd>{formatPaymentAmount(summary.total_amount_poisha)}</dd>
      </div>
    </dl>
  );
}

export default function CustomerBookingPayment({ bookingId, bookingStatus, accessToken, returnState, onUpdated }) {
  const { search } = useLocation();
  const headingId = useId();
  const heading = useRef(null);
  const inFlight = useRef(false);
  const checkedStripe = useRef(false);
  const [action, setAction] = useState(null);
  const [actionError, setActionError] = useState("");
  const [checkoutClosed, setCheckoutClosed] = useState(false);
  const [checks, setChecks] = useState(0);
  const load = useCallback((signal) => getCheckoutSummary(bookingId, signal), [bookingId]);
  const { data: summary, error, isLoading, retry } = useBookingRequest(load, {
    keepData: true, refreshKey: `${bookingStatus}:${accessToken}`, refreshIntervalMs: bookingStatus === "awaiting_otp" ? 15000 : 0,
  });
  const paymentStatus = summary?.payment_status;
  const previousStatus = useRef();
  useEffect(() => {
    if (!paymentStatus) return;
    const changed = previousStatus.current === "pending" && paymentStatus !== "pending";
    previousStatus.current = paymentStatus;
    if (changed && bookingStatus === "awaiting_otp") onUpdated();
  }, [paymentStatus, bookingStatus, onUpdated]);
  const canCheckInvoice = !error && summary?.booking_status === "completed" && (["paid", "partially_refunded", "refunded"].includes(paymentStatus));
  const loadInvoice = useCallback((signal) => findCustomerInvoiceForBooking(bookingId, signal), [bookingId]);
  let invoiceLoader = null;
  if (canCheckInvoice) invoiceLoader = loadInvoice;
  const invoiceRequest = useBookingRequest(invoiceLoader, { refreshKey: accessToken });
  const bookingSearch = new URLSearchParams(search);
  bookingSearch.delete("checkout");
  const verifying = paymentStatus === "pending" && (returnState === "returned" || summary.checkout_waiting_confirmation);
  const checkingAutomatically = verifying && checks < maximumStatusChecks;
  const busy = action !== null || isLoading;
  const canPay = summary?.can_checkout && bookingStatus === "completed" && !verifying;
  const canCancel = paymentStatus === "pending" && summary.checkout_session_id && !verifying;
  const sessionId = summary?.checkout_session_id;

  const checkStripe = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    setAction("checking");
    setActionError("");
    try {
      await checkCheckoutStatus(bookingId);
    } catch (requestError) {
      setActionError(requestError.message || "Could not check the payment status.");
    } finally {
      inFlight.current = false;
      setAction(null);
      retry();
    }
  }, [bookingId, retry]);

  useEffect(() => {
    if (returnState) heading.current?.focus();
  }, [returnState]);

  useEffect(() => {
    function refreshRestoredPage(event) {
      if (!event.persisted) return;
      // The browser may restore the page at the moment it was leaving for Stripe.
      inFlight.current = false;
      setAction(null);
      retry();
    }
    window.addEventListener("pageshow", refreshRestoredPage);
    return () => window.removeEventListener("pageshow", refreshRestoredPage);
  }, [retry]);

  useEffect(() => {
    if (!checkingAutomatically || busy || error) return;
    const timer = window.setTimeout(() => {
      setChecks((count) => count + 1);
      if (sessionId && !checkedStripe.current) {
        checkedStripe.current = true;
        checkStripe();
      } else {
        retry();
      }
    }, checkDelayMs);
    return () => window.clearTimeout(timer);
  }, [checkingAutomatically, busy, error, retry, sessionId, checkStripe]);

  async function openStripe() {
    if (!canPay || error || busy || inFlight.current) return;
    inFlight.current = true;
    setAction("opening");
    setActionError("");
    try {
      const session = await startCheckout(bookingId);
      const checkoutUrl = new URL(session.checkout_url);
      if (checkoutUrl.origin !== "https://checkout.stripe.com") {
        throw new Error("Stripe returned an invalid checkout link.");
      }
      window.location.assign(checkoutUrl.href);
    } catch (requestError) {
      setActionError(requestError.message || "Could not open Stripe Checkout.");
      setAction(null);
      inFlight.current = false;
      retry();
    }
  }

  async function closeStripe() {
    if (!canCancel || error || busy || inFlight.current) return;
    inFlight.current = true;
    setAction("cancelling");
    setActionError("");
    try {
      const result = await cancelCheckout(bookingId, summary.checkout_session_id);
      setCheckoutClosed(result.payment_status === "unpaid");
    } catch (requestError) {
      setActionError(requestError.message || "Could not cancel this Checkout Session.");
    } finally {
      setAction(null);
      inFlight.current = false;
      retry();
    }
  }

  let statusLabel = "Payment summary";
  let message = "";
  let checkoutButton = "Continue to Stripe";
  let cancelButton = "Cancel checkout";
  if (paymentStatus === "pending") checkoutButton = "Resume Stripe Checkout";
  if (action === "opening") checkoutButton = "Opening Stripe…";
  if (action === "cancelling") cancelButton = "Cancelling checkout…";
  if (verifying) {
    statusLabel = "Verifying payment";
    message = "Stripe is confirming your payment. This can take a moment.";
    if (!checkingAutomatically) message = "Confirmation is taking longer than expected. You can check again here.";
  } else if (paymentStatus === "paid") {
    statusLabel = "Paid";
    message = summary.checkout_blocked_reason || "Your payment has been confirmed.";
  } else if (paymentStatus === "refunded") {
    statusLabel = "Refunded";
    message = summary.checkout_blocked_reason || "Your payment has been refunded.";
  } else if (paymentStatus === "pending") {
    statusLabel = "Checkout in progress";
    if (returnState === "cancelled") message = "You returned from Stripe. You can resume checkout or cancel this attempt.";
    if (summary.checkout_blocked_reason) message = summary.checkout_blocked_reason;
  } else if (paymentStatus === "unpaid") {
    statusLabel = "Unpaid";
    if (canPay) message = "Review the total before continuing to Stripe.";
    if (checkoutClosed) message = "Checkout cancelled. You can start a new payment.";
    if (!canPay && summary.checkout_blocked_reason) message = summary.checkout_blocked_reason;
  }

  if (bookingStatus === "awaiting_otp" && !verifying) {
    if (paymentStatus === "pending") message = "OTP verification is paused. Resume payment in Disputes or cancel checkout here.";
    if (paymentStatus === "paid") message = "Payment confirmed. Follow the dispute below.";
    if (paymentStatus === "unpaid") message = checkoutClosed || returnState
      ? "Checkout closed without payment. Check your draft or start again below."
      : "For normal completion, pay after OTP verification. To dispute this service, save a complaint below first.";
  }
  if (paymentStatus === "partially_refunded") {
    statusLabel = "Partially refunded";
    message = "Your invoice shows the confirmed refund and final payment.";
  }
  return (<>
    <section className="booking-details-card booking-payment" aria-labelledby={headingId}>
      <h2 id={headingId} ref={heading} tabIndex={-1}>Payment</h2>
      {isLoading && !summary && <p role="status">Loading payment summary…</p>}
      {error && <BookingRequestError error={error} fallback="Could not load the payment summary." onRetry={retry} />}
      {summary && !error && (
        <div className="booking-payment__layout">
          <CheckoutAmounts summary={summary} />
          <div className="booking-payment__controls">
            <div role="status">
              <strong className={`booking-payment__status booking-payment__status--${paymentStatus}`}>{statusLabel}</strong>
              {message && <p>{message}</p>}
            </div>
            {actionError && paymentStatus !== "paid" && paymentStatus !== "refunded" &&
              <p className="booking-details-error" role="alert">{actionError}</p>}
            {canPay && (
              <>
                <p className="booking-payment__sandbox">Stripe Sandbox · Test payments only</p>
                <button className="booking-details-primary" type="button" onClick={openStripe} disabled={busy}>
                  {checkoutButton}
                </button>
              </>
            )}
            {canCancel && (
              <button className="booking-details-secondary" type="button" onClick={closeStripe} disabled={busy}>
                {cancelButton}
              </button>
            )}
            {paymentStatus === "pending" && (
              <button className="booking-management__button" type="button" onClick={checkStripe} disabled={busy}>
                Check payment status
              </button>
            )}
            {invoiceRequest.error && (
              <BookingRequestError error={invoiceRequest.error} fallback="Could not check for an invoice." onRetry={invoiceRequest.retry} />
            )}
            {invoiceRequest.data === null && <p>Invoice unavailable for this booking.</p>}
            {invoiceRequest.data && (
              <Link className="booking-management__button"
                to={{ pathname: `${bookingPaths.customer}/${bookingId}/invoice`, search: bookingSearch.toString() }}>
                View invoice
              </Link>
            )}
          </div>
        </div>
      )}
    </section>
    {!error && (["paid", "partially_refunded", "refunded"].includes(paymentStatus)) && (
      <CustomerBookingRefunds summary={summary} accessToken={accessToken} onPaymentRefresh={retry} />
    )}
  </>);
}
