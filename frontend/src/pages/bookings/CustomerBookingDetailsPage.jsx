
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import BookingActionNotice from "../../components/bookings/BookingActionNotice.jsx";
import BookingHistoryTimeline from "../../components/bookings/BookingHistoryTimeline.jsx";
import CustomerBookingActions from "../../components/bookings/CustomerBookingActions.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { getJson, patchJson } from "../../services/api.js";
import { getBookingHistory } from "../../services/bookingRequestService.js";
import "./CustomerBookingDetailsPage.css";

function formatPrice(value) {
  return `৳${Number(value).toLocaleString("en-BD", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Not available"
    : date.toLocaleString("en-BD", { dateStyle: "medium", timeStyle: "short" });
}

function toLocalDateTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}

export default function CustomerBookingDetailsPage() {
  const { bookingId } = useParams();
  const { search } = useLocation();
  const bookingsLocation = { pathname: bookingPaths.customer, search };

  const [details, setDetails] = useState(null);
  const [images, setImages] = useState({});
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);
  const [isEditing, setIsEditing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [appointmentAt, setAppointmentAt] = useState("");
  const [serviceAddress, setServiceAddress] = useState("");
  const [problemDescriptions, setProblemDescriptions] = useState({});
  const [attempt, setAttempt] = useState(0);
  const [notice, setNotice] = useState(null);
  const bookingHeading = useRef(null);
  const hasCurrentBooking = details?.booking.booking_id?.toLowerCase() === bookingId.toLowerCase();
  const loadHistory = useCallback((signal) => getBookingHistory(bookingId, signal), [bookingId]);
  const history = useBookingRequest(hasCurrentBooking ? loadHistory : null);
  const actionNotice = notice?.bookingId === bookingId ? notice : null;

  useEffect(() => {
    let isCurrent = true;

    async function loadBooking() {
      setIsLoading(true);
      setError(null);

      try {
        const [data, attachmentData] = await Promise.all([
          getJson(`/api/bookings/${bookingId}`, { authenticated: true }),
          getJson(`/api/bookings/${bookingId}/attachments`, { authenticated: true }),
        ]);

        if (!isCurrent) return;

        setDetails(data);

        setAppointmentAt(toLocalDateTime(data.booking.appointment_at));
        setServiceAddress(data.booking.service_address || "");

        setProblemDescriptions(
          Object.fromEntries(
            data.services.map((service) => [
              service.service_id,
              service.problem_description || "",
            ]),
          ),
        );

        const imageMap = {};

        for (const service of attachmentData.services || []) {
          imageMap[service.service_id] = service.images || [];
        }

        setImages(imageMap);
      } catch (err) {
        if (isCurrent) {
          setError({ bookingId, message: err.message || "Unable to load booking details." });
        }
      } finally {
        if (isCurrent) setIsLoading(false);
      }
    }

    loadBooking();

    return () => {
      isCurrent = false;
    };
  }, [bookingId, attempt]);

  async function handleSave(event) {
    event.preventDefault();
    setSaveError("");

    if (!appointmentAt || new Date(appointmentAt).getTime() <= Date.now()) {
      setSaveError("Please select a future appointment date and time.");
      return;
    }

    if (!serviceAddress.trim()) {
      setSaveError("Service address cannot be empty.");
      return;
    }

    if (details.services.some(
      (service) => !problemDescriptions[service.service_id]?.trim(),
    )) {
      setSaveError("Every service must have a problem description.");
      return;
    }

    const payload = {
      appointment_at: new Date(appointmentAt).toISOString(),
      service_address: serviceAddress.trim(),
      problem_descriptions: details.services.map((service) => ({
        service_id: service.service_id,
        problem_description: problemDescriptions[service.service_id].trim(),
      })),
    };

    setIsSaving(true);

    try {
      const updated = await patchJson(
        `/api/bookings/${bookingId}`,
        payload,
        { authenticated: true },
      );

      setDetails((current) => ({
        ...current,
        booking: { ...current.booking, ...updated },
        services: current.services.map((service) => ({
          ...service,
          problem_description: problemDescriptions[service.service_id].trim(),
        })),
      }));

      setIsEditing(false);
    } catch (err) {
      setSaveError(err.message || "Unable to update booking.");
    } finally {
      setIsSaving(false);
    }
  }

  function handleBookingResult(result) {
    setNotice({ ...result, bookingId });
    setIsLoading(true);
    setAttempt((previous) => previous + 1);
    history.retry();
  }

  const bookingError = error?.bookingId === bookingId ? error.message : "";

  if (!hasCurrentBooking && !bookingError) {
    return (
      <main className="booking-details-page">
        <p role="status">Loading booking details...</p>
      </main>
    );
  }

  if (bookingError) {
    return (
      <main className="booking-details-page">
        <BookingActionNotice notice={actionNotice} />
        <p className="booking-details-error" role="alert">
          {bookingError}
        </p>
        <Link to={bookingsLocation}>Back to My Bookings</Link>
      </main>
    );
  }

  const booking = details.booking;
  const status = booking.status?.toLowerCase();
  const canEdit = status === "pending";

  return (
    <main className="booking-details-page">
      <Link to={bookingsLocation} className="booking-details-back">
        ← Back to My Bookings
      </Link>
      <BookingActionNotice notice={actionNotice} />

      <div className="booking-details-heading">
        <h1 ref={bookingHeading} tabIndex={-1}>Booking Details</h1>

        <div className="booking-details-heading-actions">
          <span className={`booking-details-status booking-details-status--${status}`}>
            {status}
          </span>
          <CustomerBookingActions
            key={booking.booking_id}
            bookingId={booking.booking_id}
            status={status}
            disabled={isLoading || isEditing || isSaving}
            returnFocusRef={bookingHeading}
            onResult={handleBookingResult}
          />
        </div>
      </div>

      <div className="booking-details-grid">
        <section className="booking-details-card">
          <h2>Appointment Information</h2>

          {isEditing ? (
            <form onSubmit={handleSave}>
              <div className="booking-details-field">
                <label htmlFor="editAppointmentAt">Appointment date and time</label>
                <input
                  id="editAppointmentAt"
                  type="datetime-local"
                  min={toLocalDateTime(new Date().toISOString())}
                  value={appointmentAt}
                  onChange={(event) => setAppointmentAt(event.target.value)}
                  required
                />
              </div>

              <div className="booking-details-field">
                <label htmlFor="editServiceAddress">Service address</label>
                <textarea
                  id="editServiceAddress"
                  rows="3"
                  value={serviceAddress}
                  onChange={(event) => setServiceAddress(event.target.value)}
                  required
                />
              </div>

              <h2>Problem Descriptions</h2>

              {details.services.map((service) => (
                <div className="booking-details-field" key={service.service_id}>
                  <label htmlFor={`problem-${service.service_id}`}>
                    {service.service_name || "Service"}
                  </label>
                  <textarea
                    id={`problem-${service.service_id}`}
                    rows="4"
                    value={problemDescriptions[service.service_id] || ""}
                    onChange={(event) =>
                      setProblemDescriptions((current) => ({
                        ...current,
                        [service.service_id]: event.target.value,
                      }))
                    }
                    required
                  />
                </div>
              ))}

              {saveError && (
                <p className="booking-details-error" role="alert">{saveError}</p>
              )}

              <div className="booking-details-actions">
                <button type="submit" className="booking-details-primary" disabled={isSaving}>
                  {isSaving ? "Saving..." : "Save Changes"}
                </button>

                <button
                  type="button"
                  className="booking-details-secondary"
                  onClick={() => {
                    setAppointmentAt(toLocalDateTime(booking.appointment_at));
                    setServiceAddress(booking.service_address || "");
                    setProblemDescriptions(
                      Object.fromEntries(
                        details.services.map((service) => [
                          service.service_id,
                          service.problem_description || "",
                        ]),
                      ),
                    );
                    setSaveError("");
                    setIsEditing(false);
                  }}
                  disabled={isSaving}
                >
                  Cancel
                </button>
              </div>
            </form>
          ) : (
            <>
              <div className="booking-details-info">
                <span>Provider</span>
                <strong>{booking.provider_name || "Service provider"}</strong>
              </div>

              <div className="booking-details-info">
                <span>Appointment</span>
                <strong>{formatDate(booking.appointment_at)}</strong>
              </div>

              <div className="booking-details-info">
                <span>Service address</span>
                <strong>{booking.service_address}</strong>
              </div>

              <div className="booking-details-info">
                <span>Booking requested</span>
                <strong>{formatDate(booking.created_at)}</strong>
              </div>
            </>
          )}
        </section>

        <section className="booking-details-card">
          <h2>Booked Services</h2>

          {details.services.map((service) => (
            <div className="booking-details-service" key={service.service_id}>
              <div className="booking-details-service-heading">
                <h3>{service.service_name || "Service"}</h3>
                <strong>{formatPrice(service.agreed_price)}</strong>
              </div>

              <p>{service.problem_description}</p>

              <div className="booking-details-gallery">
                {(images[service.service_id] || []).length > 0 ? (
                  images[service.service_id].map((image) => (
                    <a
                      href={image.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      key={image.path}
                      className="booking-details-image-link"
                    >
                      <img
                        src={image.url}
                        alt={`Problem image for ${service.service_name || "booked service"}`}
                        loading="lazy"
                      />
                    </a>
                  ))
                ) : (
                  <span className="booking-details-attachments">
                    No images attached
                  </span>
                )}
              </div>
            </div>
          ))}

          {!isEditing && canEdit && (
            <button
              type="button"
              className="booking-details-primary"
              disabled={isLoading}
              onClick={() => {
                setSaveError("");
                setIsEditing(true);
              }}
            >
              Edit Booking
            </button>
          )}

          {!canEdit && (
            <p className="booking-details-muted">
              Only pending bookings can be edited.
            </p>
          )}
        </section>

        <section className="booking-details-card booking-details-pricing">
          <h2>Price Breakdown</h2>

          <div className="booking-details-info">
            <span>Service subtotal</span>
            <strong>{formatPrice(details.subtotal)}</strong>
          </div>

          <div className="booking-details-info">
            <span>Platform fee</span>
            <strong>{formatPrice(details.platform_fee)}</strong>
          </div>

          <div className="booking-details-info">
            <span>Tax</span>
            <strong>{formatPrice(details.tax_amount)}</strong>
          </div>

          <div className="booking-details-total">
            <span>Total</span>
            <strong>{formatPrice(details.total_amount)}</strong>
          </div>
        </section>

        <BookingHistoryTimeline request={history} className="booking-details-card" heading="Status History" />
      </div>
    </main>
  );
}
