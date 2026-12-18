import BookingRequestError from "./BookingRequestError.jsx";
import "./BookingSummaryCards.css";

const counts = [
  ["total", "Total Bookings"],
  ["pending", "Pending"],
  ["accepted", "Accepted"],
  ["on_the_way", "On the Way"],
  ["in_progress", "In Progress"],
  ["awaiting_otp", "Awaiting OTP Verification"],
  ["completed", "Completed"],
  ["declined", "Declined"],
  ["cancelled", "Cancelled"],
];

export default function BookingSummaryCards({ request }) {
  const { data, error, isLoading, retry } = request;

  return (
    <section className="booking-management__panel" aria-labelledby="booking-summary">
      <h2 id="booking-summary">Booking summary</h2>
      {isLoading && <p role="status">Loading booking summary…</p>}
      {error && (
        <BookingRequestError error={error} fallback="Could not load the booking summary." onRetry={retry} />
      )}
      {data && (
        <dl className="booking-management__summary">
          {counts.map(([key, label]) => (
            <div key={key}>
              <dt>{label}</dt>
              <dd>{data[key]}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
