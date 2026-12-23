import { formatBookingSlot } from "../../utils/bookingSchedule.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth.js";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { isBookingId } from "../../services/bookingRequestService.js";
import { findCustomerInvoiceForBooking, getCustomerInvoice, getCustomerInvoicePdf, resendCustomerInvoice } from "../../services/invoiceService.js";
import { formatBookingTime, formatPaymentAmount } from "../../utils/bookingFormatting.js";
import InvoiceStatus from "./InvoiceStatus.jsx";
import "./CustomerInvoiceDetailsPage.css";

function saveInvoiceFile(pdf, invoiceNumber) {
  if (pdf.type !== "application/pdf") throw new Error("The server did not return an invoice PDF.");
  const url = URL.createObjectURL(pdf);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${invoiceNumber.replace(/[^A-Za-z0-9_-]/g, "-")}.pdf`;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function InvoiceAmount({ label, poisha }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{formatPaymentAmount(poisha)}</dd>
    </div>
  );
}

function InvoiceBreakdown({ invoice }) {
  return (
    <section className="customer-invoices__card invoice-details__breakdown">
      <h2>Services and charges</h2>
      <ul className="invoice-details__items">
        {invoice.service_items.map((item) => (
          <li key={item.service_id}>
            <div>
              <strong>{item.service_name}</strong>
              <p>{item.quantity} × {formatPaymentAmount(item.unit_price_poisha)} per slot</p>
            </div>
            <strong>{formatPaymentAmount(item.total_poisha)}</strong>
          </li>
        ))}
      </ul>
      <dl className="invoice-details__totals">
        <InvoiceAmount label="Service fee" poisha={invoice.service_fee_poisha} />
        <InvoiceAmount label="Platform fee" poisha={invoice.platform_fee_poisha} />
        <InvoiceAmount label="Tax" poisha={invoice.tax_poisha} />
        <InvoiceAmount label="Original payment" poisha={invoice.total_paid_poisha} />
        <InvoiceAmount label="Confirmed refund" poisha={invoice.refund_amount_poisha} />
        <InvoiceAmount label="Net payment" poisha={invoice.net_paid_poisha} />
      </dl>
    </section>
  );
}

function InvoiceBookingInfo({ invoice }) {
  return (
    <section className="customer-invoices__card">
      <h2>Booking and payment</h2>
      <dl className="invoice-details__facts">
        <div><dt>Customer</dt><dd>{invoice.customer_name}<br />{invoice.customer_email}</dd></div>
        <div><dt>Provider</dt><dd>{invoice.provider_name}</dd></div>
        <div><dt>Service completed</dt><dd>{formatBookingTime(invoice.completed_at)}</dd></div>
        {invoice.appointment_date && <div><dt>Appointment</dt><dd>{invoice.appointment_date} · Slots {invoice.slot_numbers.map(formatBookingSlot).join(", ")}</dd></div>}
        {invoice.stripe_refund_id && <div><dt>Stripe refund</dt><dd>{invoice.stripe_refund_id}</dd></div>}
        {invoice.resolution && <div><dt>Settlement</dt><dd>{invoice.resolution.replaceAll("_", " ")} · {invoice.resolution_note}</dd></div>}
        <div><dt>Payment confirmed</dt><dd>{formatBookingTime(invoice.paid_at)}</dd></div>
        <div><dt>Payment reference</dt><dd>{invoice.stripe_payment_intent_id}</dd></div>
        <div><dt>Booking reference</dt><dd><Link to={`${bookingPaths.customer}/${invoice.booking_id}`}>{invoice.booking_id}</Link></dd></div>
      </dl>
    </section>
  );
}

function InvoiceDetails({ invoiceId, accessToken, bookingLocation }) {
  const load = useCallback((signal) => getCustomerInvoice(invoiceId, signal), [invoiceId]);
  const request = useBookingRequest(load, { refreshKey: accessToken, keepData: true });
  const { data: invoice, error, isLoading, retry } = request;
  const actionRequest = useRef(null);
  const [action, setAction] = useState("");
  const [notice, setNotice] = useState("");
  const [actionError, setActionError] = useState("");
  const [retryDelay, setRetryDelay] = useState(0);
  const pdfReady = invoice?.pdf_status === "ready";
  const emailActive = invoice?.email_status === "queued" || invoice?.email_status === "sending";
  const pdfFailed = invoice?.pdf_status === "failed";
  const awaitingUpdate = Boolean(invoice) && (pdfReady ? emailActive : !pdfFailed || Boolean(invoice.pdf_next_attempt_at));
  const actionDisabled = !pdfReady || Boolean(action) || isLoading;

  useEffect(() => {
    return () => actionRequest.current?.abort();
  }, []);

  useEffect(() => {
    if (!retryDelay) return;
    const timer = window.setTimeout(() => setRetryDelay(0), retryDelay * 1000);
    return () => window.clearTimeout(timer);
  }, [retryDelay]);

  useEffect(() => {
    if (!awaitingUpdate || isLoading || error || action) return;
    // Refresh only while the invoice worker has more work to do.
    const timer = window.setTimeout(retry, 10000);
    return () => window.clearTimeout(timer);
  }, [awaitingUpdate, isLoading, error, action, retry]);

  async function runAction(nextAction) {
    if (actionDisabled || actionRequest.current) return;
    if (nextAction === "resend" && (emailActive || retryDelay)) return;
    const controller = new AbortController();
    actionRequest.current = controller;
    setAction(nextAction);
    setNotice("");
    setActionError("");
    try {
      if (nextAction === "download") {
        const pdf = await getCustomerInvoicePdf(invoiceId, controller.signal);
        if (controller.signal.aborted) return;
        saveInvoiceFile(pdf, invoice.invoice_number);
      } else {
        await resendCustomerInvoice(invoiceId, controller.signal);
        if (controller.signal.aborted) return;
        setNotice("Email queued for your account address.");
        retry();
      }
    } catch (actionFailure) {
      if (controller.signal.aborted) return;
      if (nextAction === "resend" && actionFailure.status === 429) {
        const seconds = Number(actionFailure.retryAfter);
        if (Number.isInteger(seconds) && seconds > 0) {
          setRetryDelay(Math.min(seconds, 60));
          return;
        }
      }
      setActionError(actionFailure.message || "Could not complete the request. Try again.");
      if (actionFailure.status === 409) retry();
    } finally {
      actionRequest.current = null;
      if (!controller.signal.aborted) setAction("");
    }
  }

  let errorMessage = "Could not load this invoice. Try refreshing.";
  if (error?.status === 404) errorMessage = "Invoice not found.";
  if (error?.status === 401) errorMessage = "Your session expired. Sign in again to view your invoice.";
  let pdfMessage = "The PDF will be available once it’s generated.";
  if (pdfFailed) pdfMessage = invoice.pdf_next_attempt_at
    ? "PDF generation failed. Another attempt is scheduled."
    : "PDF generation failed after the final attempt. Contact support for your invoice.";
  let downloadLabel = "Download PDF";
  if (action === "download") downloadLabel = "Downloading…";
  let resendLabel = "Resend email";
  if (action === "resend") resendLabel = "Queuing email…";

  return (
    <main className="customer-invoices invoice-details">
      <Link to={bookingLocation}>Back to booking</Link>
      <header className="customer-invoices__heading">
        <div>
          <h1>{invoice?.invoice_number ?? "Invoice"}</h1>
          {invoice && !error && <p>Issued {formatBookingTime(invoice.issued_at)}</p>}
        </div>
        <button className="booking-management__button" type="button" onClick={retry}
          disabled={isLoading || Boolean(action)}>Refresh</button>
      </header>

      {isLoading && !invoice && <p role="status">Loading invoice…</p>}
      {error && <p className="customer-invoices__error" role="alert">{errorMessage}</p>}
      {invoice && !error && <>
        <section className="customer-invoices__card invoice-details__summary" aria-label="Invoice status and actions">
          {invoice.is_test && <p className="invoice-details__sandbox">Stripe Sandbox test transaction. No real money transferred.</p>}
          <div className="invoice-details__status-actions">
            <InvoiceStatus pdfStatus={invoice.pdf_status} emailStatus={invoice.email_status} />
            <div className="invoice-details__buttons">
              <button className="booking-management__button invoice-details__download" type="button"
                disabled={actionDisabled} onClick={() => runAction("download")}>{downloadLabel}</button>
              <button className="booking-management__button" type="button"
                disabled={actionDisabled || emailActive || Boolean(retryDelay)} onClick={() => runAction("resend")}>{resendLabel}</button>
            </div>
          </div>
          {!pdfReady && <p>{pdfMessage}</p>}
          {notice && <p role="status">{notice}</p>}
          {retryDelay > 0 && <p className="customer-invoices__error" role="alert">Please wait before requesting another invoice email.</p>}
          {actionError && <p className="customer-invoices__error" role="alert">{actionError}</p>}
        </section>
        <InvoiceBreakdown invoice={invoice} />
        <InvoiceBookingInfo invoice={invoice} />
      </>}
    </main>
  );
}

export default function CustomerInvoiceDetailsPage() {
  const { bookingId } = useParams();
  const { search } = useLocation();
  const { accessToken, account } = useAuth();
  const validBooking = isBookingId(bookingId);
  const load = useCallback((signal) => findCustomerInvoiceForBooking(bookingId, signal), [bookingId]);
  const request = useBookingRequest(validBooking ? load : null, { refreshKey: accessToken });
  const bookingSearch = new URLSearchParams(search);
  bookingSearch.delete("checkout");
  const bookingLocation = { pathname: bookingPaths.customer, search: bookingSearch.toString() };
  if (validBooking) bookingLocation.pathname = `${bookingPaths.customer}/${bookingId}`;

  if (request.data) {
    return <InvoiceDetails key={`${account.id}:${request.data.id}`} invoiceId={request.data.id}
      accessToken={accessToken} bookingLocation={bookingLocation} />;
  }

  return (
    <main className="customer-invoices invoice-details">
      <Link to={bookingLocation}>Back to booking</Link>
      <h1>Invoice</h1>
      {request.isLoading && <p role="status">Finding the invoice for this booking…</p>}
      {request.error && <p className="customer-invoices__error" role="alert">Could not find the invoice. Try again.</p>}
      {!request.isLoading && !request.error && <p>No invoice is available for this booking.</p>}
      {request.error && <button className="booking-management__button" type="button" onClick={request.retry}>Try again</button>}
    </main>
  );
}
