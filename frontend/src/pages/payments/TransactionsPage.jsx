import { useCallback } from "react";
import { Link, useSearchParams } from "react-router-dom";
import BookingRequestError from "../../components/bookings/BookingRequestError.jsx";
import { useAuth } from "../../hooks/useAuth.js";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { listPaymentTransactions } from "../../services/paymentService.js";
import { bookingStatusLabel, formatBookingTime, formatPaymentAmount } from "../../utils/bookingFormatting.js";
import "./TransactionsPage.css";

const pageSize = 20;
const maximumPage = 1_000_000;

function TransactionRow({ transaction, bookingsPath }) {
  let title = "Checkout";
  if (transaction.kind === "refund") title = "Refund";
  if (transaction.dispute_related) title = `Dispute · ${title}`;
  const bookingPath = `${bookingsPath}/${transaction.booking_id}`;
  const hasStripeReference = Boolean(
    transaction.stripe_checkout_session_id || transaction.stripe_payment_intent_id || transaction.stripe_refund_id,
  );
  const failures = transaction.card_failure_count;
  let decline = "1 card decline in this checkout.";
  if (failures > 1) decline = `${failures} card declines in this checkout.`;

  return (
    <li className="transactions-page__row">
      <div className="transactions-page__row-heading">
        <div>
          <h2>{title}</h2>
          <time dateTime={transaction.created_at}>{formatBookingTime(transaction.created_at)}</time>
        </div>
        <div className="transactions-page__result">
          <strong>{formatPaymentAmount(transaction.amount_poisha)}</strong>
          <span className={`transactions-page__badge transactions-page__badge--${transaction.status}`}>
            {bookingStatusLabel(transaction.status)}
          </span>
        </div>
      </div>
      <div className="transactions-page__row-links">
        <Link to={bookingPath}>View booking</Link>
        {hasStripeReference && (
          <details className="transactions-page__references">
            <summary>Stripe references</summary>
            <dl>
              {transaction.stripe_checkout_session_id && (
                <div><dt>Checkout session</dt><dd>{transaction.stripe_checkout_session_id}</dd></div>
              )}
              {transaction.stripe_payment_intent_id && (
                <div><dt>PaymentIntent</dt><dd>{transaction.stripe_payment_intent_id}</dd></div>
              )}
              {transaction.stripe_refund_id && (
                <div><dt>Refund</dt><dd>{transaction.stripe_refund_id}</dd></div>
              )}
            </dl>
          </details>
        )}
      </div>
      <p className="transactions-page__payment-state">Booking payment: {bookingStatusLabel(transaction.payment_status)}</p>
      {failures > 0 && <p className="transactions-page__note">{decline}</p>}
      {transaction.last_error_message && <p className="transactions-page__note">{transaction.last_error_message}</p>}
    </li>
  );
}

export default function TransactionsPage() {
  const { account, accessToken } = useAuth();
  const [search, setSearch] = useSearchParams();
  const requestedPage = Number(search.get("page"));
  let page = 1;
  if (Number.isInteger(requestedPage) && requestedPage >= 1 && requestedPage <= maximumPage) {
    page = requestedPage;
  }

  const load = useCallback((signal) => listPaymentTransactions(page, pageSize, signal), [page]);
  const { data, error, isLoading, retry } = useBookingRequest(load, { refreshKey: accessToken });
  const bookingsPath = bookingPaths[account.role];
  const transactions = data?.items ?? [];
  let title = "Transactions";
  if (account.role === "provider") title = "Booking transactions";

  function goToPage(nextPage) {
    const nextSearch = new URLSearchParams(search);
    if (nextPage === 1) nextSearch.delete("page");
    else nextSearch.set("page", String(nextPage));
    setSearch(nextSearch);
  }

  return (
    <main className="transactions-page">
      <header className="transactions-page__heading">
        <div>
          <h1>{title}</h1>
          <p>Stripe Sandbox checkout attempts and refunds for your bookings.</p>
        </div>
        <button className="booking-management__button" type="button" onClick={retry} disabled={isLoading}>
          Refresh
        </button>
      </header>

      <section className="transactions-page__panel" aria-label="Transaction history" aria-busy={isLoading}>
        {isLoading && <p role="status">Loading transactions…</p>}
        {error && <BookingRequestError error={error} fallback="Could not load transactions." onRetry={retry} />}
        {data && transactions.length === 0 && page === 1 && (
          <div className="transactions-page__empty">
            <h2>No transactions yet</h2>
            <p>Checkout attempts and refunds will appear here when there is payment activity.</p>
            <Link to={bookingsPath}>View bookings</Link>
          </div>
        )}
        {data && transactions.length === 0 && page > 1 && <p>No transactions on this page.</p>}
        {transactions.length > 0 && (
          <ul className="transactions-page__list">
            {transactions.map((transaction) => (
              <TransactionRow key={transaction.id} transaction={transaction} bookingsPath={bookingsPath} />
            ))}
          </ul>
        )}
        {(page > 1 || data?.has_more) && (
          <nav className="transactions-page__pagination" aria-label="Transaction pages">
            <button className="booking-management__button" type="button" disabled={page === 1}
              onClick={() => goToPage(page - 1)}>Previous</button>
            <span>Page {page}</span>
            <button className="booking-management__button" type="button" disabled={!data?.has_more || page === maximumPage}
              onClick={() => goToPage(page + 1)}>Next</button>
          </nav>
        )}
      </section>
    </main>
  );
}
