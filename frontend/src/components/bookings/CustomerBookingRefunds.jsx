import { useCallback, useId } from "react";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { getBookingRefundRequests } from "../../services/paymentService.js";
import { formatBookingTime, formatPaymentAmount } from "../../utils/bookingFormatting.js";
import { refundStatusLabel } from "../../utils/refundStatus.js";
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
  const load = useCallback((signal) => getBookingRefundRequests(bookingId, signal), [bookingId]);
  const { data, error, isLoading, retry } = useBookingRequest(load, {
    refreshKey: `${accessToken}:${summary.booking_status}:${summary.payment_status}`, keepData: true,
    refreshIntervalMs: summary.booking_status === "awaiting_otp" ? 30000 : 0,
  });
  const requests = data ?? [];
  if (!error && !requests.length) return null;
  return (
    <section className="booking-details-card booking-refunds" aria-labelledby={labelId}>
      <div className="booking-refunds__heading">
        <h2 id={labelId}>Refunds</h2>
        <button className="booking-management__button" type="button" disabled={isLoading}
          onClick={() => { retry(); onPaymentRefresh(); }}>
          Refresh refunds
        </button>
      </div>
      {isLoading && !data && <p role="status">Loading refund requests…</p>}
      {error && <BookingRequestError error={error} fallback="Could not load refund requests." onRetry={retry} />}
      {!error && requests.length > 0 && (
        <ul className="booking-refunds__list">
          {requests.map((request) => <CustomerRefundRecord key={request.id} request={request} />)}
        </ul>
      )}
    </section>
  );
}
