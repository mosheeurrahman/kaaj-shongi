import { useEffect, useRef, useState } from "react";
import { isBookingQuoteExpired } from "../utils/bookingQuote.js";

export default function BookingQuoteReview({
  quote, draft, providerName, loading, error, bookingState, quoteSessionChanged,
  onEdit, onRefresh, onConfirm, onRetry,
}) {
  const heading = useRef(null);
  const [expiredQuote, setExpiredQuote] = useState(null);
  const expired = expiredQuote === quote || isBookingQuoteExpired(quote.expires_at);
  const submitting = bookingState.status === "submitting";
  const uncertain = bookingState.status === "uncertain";
  const conflict = bookingState.status === "conflict";
  const needsQuote = expired || quoteSessionChanged || bookingState.status === "requote";

  useEffect(() => {
    heading.current?.focus();
  }, []);

  useEffect(() => {
    if (isBookingQuoteExpired(quote.expires_at)) return;
    const timer = window.setTimeout(
      () => setExpiredQuote(quote),
      Date.parse(quote.expires_at) - Date.now(),
    );
    return () => window.clearTimeout(timer);
  }, [quote]);

  function confirmBooking() {
    if (loading || bookingState.status !== "idle" || needsQuote) return;
    if (isBookingQuoteExpired(quote.expires_at)) {
      setExpiredQuote(quote);
      return;
    }
    onConfirm();
  }

  return (
    <section className="booking-quote" aria-labelledby="booking-quote-title">
      <h3 id="booking-quote-title" ref={heading} tabIndex={-1}>Review your price quote</h3>
      <p>Services from {providerName}</p>
      <p>Preferred appointment {new Date(draft.appointment_at).toLocaleString()}</p>
      <p className="service-details-text">{draft.service_address}</p>

      <BookingPriceBreakdown price={quote} />

      <p>Quotes expire 10 minutes after they’re issued.</p>
      <p>Expires at <time dateTime={quote.expires_at}>{new Date(quote.expires_at).toLocaleString()}</time></p>
      {expired && !uncertain && !submitting && !conflict && (
        <p className="account-error" role="status">This quote has expired. Request a new quote to continue.</p>
      )}
      {quoteSessionChanged && !uncertain && !submitting && !conflict && (
        <p role="status">Your sign-in changed. Request a new quote to continue.</p>
      )}
      {loading && <p role="status">Requesting a price quote…</p>}
      {submitting && <p role="status">Confirming your booking…</p>}
      {error && <p className="account-error" role="alert">{error}</p>}
      {bookingState.message && <p className="account-error" role="alert">{bookingState.message}</p>}
      {uncertain && <p>We couldn’t verify whether the booking was created. Retry to check the same request.</p>}
      {conflict && <p>Check your bookings before starting another request.</p>}

      <div className="account-actions">
        {!uncertain && !submitting && !conflict && (
          <button className="refresh-button" type="button" onClick={onEdit} disabled={loading}>Edit booking details</button>
        )}
        {uncertain && (
          <button className="refresh-button service-search-button" type="button" onClick={onRetry}>
            Retry confirmation
          </button>
        )}
        {needsQuote && !uncertain && !submitting && !conflict && (
          <button className="refresh-button service-search-button" type="button" onClick={onRefresh} disabled={loading}>
            Request a new quote
          </button>
        )}
        {!needsQuote && bookingState.status === "error" && bookingState.attempt && (
          <button className="refresh-button service-search-button" type="button" onClick={onRetry}>Retry confirmation</button>
        )}
        {!needsQuote && bookingState.status === "idle" && (
          <button className="refresh-button service-search-button" type="button" onClick={confirmBooking} disabled={loading}>
            Confirm booking
          </button>
        )}
      </div>
    </section>
  );
}

export function BookingPriceBreakdown({ price }) {
  return (
    <dl className="booking-quote-prices">
      {price.services.map((service) => (
        <div key={service.service_id}>
          <dt>{service.service_name}</dt>
          <dd>{service.agreed_price}</dd>
        </div>
      ))}
      <div><dt>Subtotal</dt><dd>{price.subtotal}</dd></div>
      <div><dt>Platform fee</dt><dd>{price.platform_fee}</dd></div>
      <div><dt>Tax</dt><dd>{price.tax_amount}</dd></div>
      <div className="booking-quote-total">
        <dt><strong>Final total</strong></dt>
        <dd><strong>{price.total_amount}</strong></dd>
      </div>
    </dl>
  );
}
