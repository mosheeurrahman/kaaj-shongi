import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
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

function BookingCard({ booking }) {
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
            <span>{service.service_name}</span>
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

      <div className="customer-booking-card__id">
        Booking ID: {booking.booking_id}
      </div>

      <div className="customer-booking-card__actions">
        <Link
          to={`/my-bookings/${booking.booking_id}`}
          className="customer-booking-card__details-button"
        >
          View Details →
        </Link>
      </div>
    </article>
  );
}

export default function CustomerBookingsPage() {
  const [bookings, setBookings] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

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
  }, []);

  const currentBookings = bookings.filter((booking) =>
    ["pending", "accepted"].includes(booking.status?.toLowerCase()),
  );

  const previousBookings = bookings.filter((booking) =>
    ["declined", "cancelled"].includes(booking.status?.toLowerCase()),
  );

  if (isLoading) {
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

        <p className="customer-bookings-error" role="alert">
          {error}
        </p>

        <button
          type="button"
          className="customer-bookings-button"
          onClick={() => window.location.reload()}
        >
          Try Again
        </button>
      </main>
    );
  }

  return (
    <main className="customer-bookings-page">
      <div className="customer-bookings-heading">
        <h1>My Bookings</h1>
        <p>View and manage your service booking requests.</p>
      </div>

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
              <BookingCard
                key={booking.booking_id}
                booking={booking}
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
              <BookingCard
                key={booking.booking_id}
                booking={booking}
              />
            ))}
          </div>
        )}
      </section>
    </main>
  );
}