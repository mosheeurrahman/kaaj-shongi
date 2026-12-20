import { useCallback } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth.js";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { earningsPath } from "../../routes/earningsPath.js";
import { getEarningJob } from "../../services/providerEarningsService.js";
import { bookingStatusLabel, formatBookingTime, formatPaymentAmount } from "../../utils/bookingFormatting.js";
import { EarningsReportState } from "./EarningsReportState.jsx";
import "./ProviderEarningsPage.css";

const percentage = new Intl.NumberFormat("en-BD", { style: "percent", maximumFractionDigits: 2 });
const money = formatPaymentAmount;

function DetailList({ rows }) {
  return (
    <dl className="earnings-detail-list">
      {rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>
  );
}

function EarningDetails({ job }) {
  const refunded = job.payment_status === "refunded";
  const recordedDates = [
    ["Completed", <time key="completed" dateTime={job.completed_at}>{formatBookingTime(job.completed_at)}</time>],
    ["Earnings recognized", formatBookingTime(job.recognized_at)],
    ["Payment confirmed", <time key="paid" dateTime={job.paid_at}>{formatBookingTime(job.paid_at)}</time>],
  ];
  if (job.refunded_at) {
    recordedDates.push(["Refund confirmed", <time key="refunded" dateTime={job.refunded_at}>{formatBookingTime(job.refunded_at)}</time>]);
  }
  return (
    <>
      <section className="earnings-lifetime" aria-labelledby="job-net-heading">
        <h2 id="job-net-heading">Net earnings</h2>
        <strong>{money(job.net_poisha)}</strong>
        <span>{bookingStatusLabel(job.payment_status)}</span>
      </section>
      <div className="earnings-detail-grid">
        <section className="earnings-panel earnings-detail-panel" aria-labelledby="provider-breakdown-heading">
          <h2 id="provider-breakdown-heading">Provider earnings</h2>
          <DetailList rows={[
            ["Gross service earnings", money(job.gross_poisha)],
            [`Commission (${percentage.format(job.commission_bps / 10_000)})`, money(job.commission_poisha)],
            ["Original provider net", money(job.original_net_poisha)],
            ["Refund adjustment", money(job.refund_poisha)],
            ["Net earnings", <strong key="net">{money(job.net_poisha)}</strong>],
          ]} />
        </section>
        <section className="earnings-panel earnings-detail-panel" aria-labelledby="charge-breakdown-heading">
          <h2 id="charge-breakdown-heading">Customer payment</h2>
          <DetailList rows={[
            ["Service subtotal", money(job.gross_poisha)],
            ["Checkout platform fee", money(job.platform_fee_poisha)],
            ["Tax", money(job.tax_amount_poisha)],
            ["Original checkout total", <strong key="checkout-total">{money(job.customer_total_paid_poisha)}</strong>],
            ...(job.payment_status === "partially_refunded" ? [["Customer refund", money(job.refund_poisha)]] : []),
            ...(refunded ? [["Customer refund", money(job.customer_total_paid_poisha)]] : []),
          ]} />
        </section>
      </div>
      <section className="earnings-panel earnings-detail-panel" aria-labelledby="category-breakdown-heading">
        <h2 id="category-breakdown-heading">Category breakdown</h2>
        {job.categories.length ? (
          <div className="earnings-table-wrap">
            <table className="earnings-table" aria-label="Earnings by category for this booking" role="table">
              <thead role="rowgroup">
                <tr role="row">
                  {["Service category", "Gross", "Commission", "Refund adjustment", "Net"].map((label) => (
                    <th scope="col" key={label} role="columnheader">{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody role="rowgroup">
                {job.categories.map((category) => (
                  <tr key={category.category_id} role="row">
                    <th role="rowheader" scope="row">{category.category_name}</th>
                    <td role="cell" data-label="Gross">{money(category.gross_poisha)}</td>
                    <td role="cell" data-label="Commission">{money(category.commission_poisha)}</td>
                    <td role="cell" data-label="Refund adjustment">{money(category.refund_poisha)}</td>
                    <td role="cell" data-label="Net"><strong>{money(category.net_poisha)}</strong></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="earnings-state">No category breakdown is available for this booking.</p>}
      </section>
      <section className="earnings-panel earnings-detail-panel" aria-labelledby="payment-timeline-heading">
        <h2 id="payment-timeline-heading">Payment activity</h2>
        <DetailList rows={recordedDates} />
        <details className="earnings-references">
          <summary>Payment references</summary>
          <DetailList rows={[
            ["Payment", job.payment_id],
            ["Checkout transaction", job.checkout_transaction_id],
            ...(job.refund_transaction_id ? [["Refund transaction", job.refund_transaction_id]] : []),
          ]} />
        </details>
      </section>
    </>
  );
}

export default function ProviderEarningDetailsPage() {
  const { bookingId } = useParams();
  const { search } = useLocation();
  const { accessToken } = useAuth();
  const load = useCallback((signal) => getEarningJob(bookingId, signal), [bookingId]);
  const job = useBookingRequest(load, { refreshKey: accessToken });
  return (
    <div className="provider-earnings provider-earnings--detail">
      <Link className="earnings-back" to={{ pathname: earningsPath, search }}>← Back to earnings</Link>
      <header className="earnings-heading">
        <div>
          <h1>Job payment details</h1>
          <p>Booking #{bookingId.slice(-8).toUpperCase()}</p>
        </div>
        {job.data && <Link className="earnings-button" to={`${bookingPaths.provider}/${bookingId}`}>View booking</Link>}
      </header>
      <EarningsReportState request={job} label="job earnings">{(data) => <EarningDetails job={data} />}</EarningsReportState>
    </div>
  );
}
