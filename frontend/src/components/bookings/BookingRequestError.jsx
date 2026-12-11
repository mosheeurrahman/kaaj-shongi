import "./BookingRequestError.css";

const messages = {
  401: "Your session is no longer valid. Sign in again to continue.",
  403: "You do not have access to this booking information.",
  404: "The requested booking information could not be found.",
  422: "The booking request is invalid.",
};

export default function BookingRequestError({ error, fallback, onRetry }) {
  const message = messages[error.status] ?? fallback;

  return (
    <div className="booking-management__error">
      <p role="alert">{message}</p>
      {onRetry && !messages[error.status] && (
        <button type="button" className="booking-management__button" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}
