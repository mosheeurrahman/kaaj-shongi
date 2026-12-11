import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import BookingActionNotice from "../../components/bookings/BookingActionNotice.jsx";
import CustomerBookingActions from "../../components/bookings/CustomerBookingActions.jsx";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { getJson } from "../../services/api.js";
import "./CustomerBookingsPage.css";

function formatPrice(value) {
  return `৳${Number(value).toLocaleString("en-BD", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatDate(value) {
  if (!value) return "Not specified";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "Invalid date";

  return date.toLocaleString("en-BD", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

function CustomerBookingCard({ booking, search, isRefreshing, returnFocusRef, onBookingResult }) {
  const status = booking.status?.toLowerCase() || "unknown";

  return (
    <article className="customer-booking-card">
      <div className="customer-booking-card__header">
        <div>
          <span className="customer-booking-card__label">
            Service provider
          </span>
          <h3>{booking.provider_name || "Provider"}</h3>
        </div>

        <span className={`booking-status booking-status--${status}`}>
          {status.charAt(0).toUpperCase() + status.slice(1)}
        </span>
      </div>

      <div className="customer-booking-card__appointment">
        <span>Appointment</span>
        <strong>{formatDate(booking.appointment_at)}</strong>
      </div>

      <div className="customer-booking-card__services">
        <h4>Booked services</h4>

        {booking.services?.map((service) => (
          <div
            className="customer-booking-card__service"
            key={service.service_id}
          >
            <span>{service.service_name || "Service"}</span>
            <strong>{formatPrice(service.agreed_price)}</strong>
          </div>
        ))}
      </div>

      <div className="customer-booking-card__footer">
        <div>
          <span className="customer-booking-card__label">
            Booking total
          </span>
          <strong className="customer-booking-card__total">
            {formatPrice(booking.total_amount)}
          </strong>
        </div>

        <span className="customer-booking-card__date">
          Requested {formatDate(booking.created_at)}
        </span>
      </div>

      <div className="customer-booking-card__actions">
        <Link
          to={{ pathname: `${bookingPaths.customer}/${booking.booking_id}`, search }}
          className="customer-booking-card__details-button"
        >
          View Details →
        </Link>
        <CustomerBookingActions
          bookingId={booking.booking_id}
          status={status}
          disabled={isRefreshing}
          returnFocusRef={returnFocusRef}
          onResult={onBookingResult}
        />
      </div>
    </article>
  );
}

export default function CustomerBookingsPage() {
  const { search } = useLocation();
  const [bookings, setBookings] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [notice, setNotice] = useState(null);
  const bookingsHeading = useRef(null);

  useEffect(() => {
    let isCurrent = true;

    async function loadBookings() {
      setIsLoading(true);
      setError("");

      try {
        const data = await getJson(
          "/api/customers/me/bookings",
          { authenticated: true },
        );

        if (isCurrent) {
          setBookings(
            Array.isArray(data?.bookings) ? data.bookings : [],
          );
        }
      } catch (err) {
        if (isCurrent) {
          setError(err.message || "Unable to load your bookings.");
        }
      } finally {
        if (isCurrent) setIsLoading(false);
      }
    }

    loadBookings();

    return () => {
      isCurrent = false;
    };
  }, [attempt]);

  const currentBookings = bookings.filter((booking) =>
    ["pending", "accepted"].includes(booking.status?.toLowerCase()),
  );

  const previousBookings = bookings.filter((booking) =>
    ["declined", "cancelled"].includes(booking.status?.toLowerCase()),
  );

  function handleBookingResult(result) {
    setNotice(result);
    setIsLoading(true);
    setAttempt((previous) => previous + 1);
  }

  if (isLoading && bookings.length === 0) {
    return (
      <main className="customer-bookings-page">
        <p role="status">Loading your bookings...</p>
      </main>
    );
  }

  if (error) {
    return (
      <main className="customer-bookings-page">
        <h1>My Bookings</h1>
        <BookingActionNotice notice={notice} />

        <p className="customer-bookings-error" role="alert">
          {error}
        </p>

        <button
          type="button"
          className="customer-bookings-button"
          onClick={() => setAttempt((previous) => previous + 1)}
        >
          Try Again
        </button>
      </main>
    );
  }

  return (
    <main className="customer-bookings-page">
      <div className="customer-bookings-heading">
        <h1 ref={bookingsHeading} tabIndex={-1}>My Bookings</h1>
        <p>View and manage your service booking requests.</p>
      </div>
      <BookingActionNotice notice={notice} />

      <section className="customer-bookings-section">
        <div className="customer-bookings-section__heading">
          <h2>Current Bookings</h2>
          <span>{currentBookings.length}</span>
        </div>

        {currentBookings.length === 0 ? (
          <div className="customer-bookings-empty">
            <h3>No current bookings</h3>
            <p>Your active booking requests will appear here.</p>
          </div>
        ) : (
          <div className="customer-bookings-list">
            {currentBookings.map((booking) => (
              <CustomerBookingCard
                key={booking.booking_id}
                booking={booking}
                search={search}
                isRefreshing={isLoading}
                returnFocusRef={bookingsHeading}
                onBookingResult={handleBookingResult}
              />
            ))}
          </div>
        )}
      </section>

      <section className="customer-bookings-section">
        <div className="customer-bookings-section__heading">
          <h2>Previous Bookings</h2>
          <span>{previousBookings.length}</span>
        </div>

        {previousBookings.length === 0 ? (
          <div className="customer-bookings-empty">
            <h3>No previous bookings</h3>
            <p>
              Declined and cancelled booking requests will appear here.
            </p>
          </div>
        ) : (
          <div className="customer-bookings-list">
            {previousBookings.map((booking) => (
              <CustomerBookingCard
                key={booking.booking_id}
                booking={booking}
                search={search}
              />
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
