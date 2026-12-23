import { formatBookingTime } from "../../utils/bookingFormatting.js";
import BookingRequestError from "./BookingRequestError.jsx";
import BookingStatus from "./BookingStatus.jsx";
import "./BookingHistoryTimeline.css";

export default function BookingHistoryTimeline({ request, className, heading = "Booking history" }) {
  const { data, error, isLoading, retry } = request;
  const history = data && [...data.history].sort((first, second) => Date.parse(first.changed_at) - Date.parse(second.changed_at));

  return (
    <section className={className} aria-labelledby="booking-history-heading">
      <h2 id="booking-history-heading">{heading}</h2>
      {isLoading && <p role="status">Loading booking history…</p>}
      {error && <BookingRequestError error={error} fallback="Could not load booking history." onRetry={retry} />}
      {history?.length === 0 && <p>No status changes have been recorded.</p>}
      {history?.length > 0 && (
        <ol className="booking-management__timeline">
          {history.map((entry) => (
            <li key={entry.id}>
              <div className="booking-management__section-heading">
                <BookingStatus status={entry.status} />
                <time dateTime={entry.changed_at}>{formatBookingTime(entry.changed_at)}</time>
              </div>
              <p>{entry.changed_by === "admin" ? "Administrator" : entry.changed_by === "provider" ? "Provider" : "Customer"}</p>
              {entry.reason && <p className="booking-management__history-reason">{entry.reason}</p>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
