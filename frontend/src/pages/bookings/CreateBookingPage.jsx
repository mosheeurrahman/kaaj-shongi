import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import BookingServicePrice from "../../components/bookings/BookingServicePrice.jsx";
import BookingSlotDisplay from "../../components/bookings/BookingSlotDisplay.jsx";
import CustomerSlotPicker from "../../components/bookings/CustomerSlotPicker.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { useProviderAvailability } from "../../hooks/useProviderAvailability.js";
import { getJson } from "../../services/api.js";
import { createCustomerBooking, getBookingQuote, uploadCustomerBookingAttachments } from "../../services/schedulingService.js";
import { landingPaths } from "../../routes/landingPath.js";
import { formatBookingAmount as formatPrice } from "../../utils/bookingFormatting.js";
import { isQuoteExpired } from "../../utils/bookingSchedule.js";
import "./CreateBookingPage.css";

const MAX_FILES = 5;
const MAX_FILE_SIZE = 5 * 1024 * 1024;
const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];

export default function CreateBookingPage() {
  const { serviceId } = useParams();
  return <BookingCreation key={serviceId} serviceId={serviceId} />;
}

function BookingCreation({ serviceId }) {
  const loadService = useCallback((signal) => getJson(`/api/services/${serviceId}`, { signal }), [serviceId]);
  const { data: service, isLoading, error: serviceError, retry: retryService } = useBookingRequest(loadService);
  const availability = useProviderAvailability({ providerId: service?.provider_id });
  const slotKey = JSON.stringify(availability.selectedSlots);
  const loadQuote = useCallback((signal) => getBookingQuote(serviceId, JSON.parse(slotKey), signal), [serviceId, slotKey]);
  const quoteRequest = useBookingRequest(service && !availability.isLoading ? loadQuote : null);
  const quote = quoteRequest.data;
  const hasSchedule = availability.validDate && availability.selectedSlots.length > 0;
  const hasMatchingQuote = hasSchedule && quote?.slot_count === availability.selectedSlots.length && Boolean(quote.quote_token);

  const [form, setForm] = useState({
    serviceAddress: "",
    problemDescription: "",
  });

  const [files, setFiles] = useState([]);
  const [previews, setPreviews] = useState([]);
  const [fileError, setFileError] = useState("");

  const [review, setReview] = useState(null);
  const [quoteError, setQuoteError] = useState("");

  const [booking, setBooking] = useState(null);
  const [bookingLoading, setBookingLoading] = useState(false);
  const [bookingError, setBookingError] = useState("");

  const [uploadLoading, setUploadLoading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [attachmentsUploaded, setAttachmentsUploaded] = useState(false);

  const submission = useRef(null);
  const submitting = useRef(false);
  const uploading = useRef(false);
  const previewUrlsRef = useRef([]);
  const payload = hasMatchingQuote ? {
    appointment_date: availability.date,
    slot_numbers: availability.selectedSlots,
    service_address: form.serviceAddress.trim(),
    services: [{ service_id: serviceId, problem_description: form.problemDescription.trim() }],
    quote_token: quote.quote_token,
  } : null;
  const signature = JSON.stringify(payload);

  useEffect(() => {
    return () => {
      previewUrlsRef.current.forEach((url) => URL.revokeObjectURL(url));
      previewUrlsRef.current = [];
    };
  }, []);

  function handleChange(event) {
    const { name, value } = event.target;

    setForm((current) => ({
      ...current,
      [name]: value,
    }));

    setReview(null);
    setQuoteError("");
    setBookingError("");
  }

  function handleFileChange(event) {
    const selectedFiles = Array.from(event.target.files || []);

    if (selectedFiles.length > MAX_FILES) {
      setFileError(`You can select a maximum of ${MAX_FILES} images.`);
      event.target.value = "";
      return;
    }

    const invalidType = selectedFiles.find(
      (file) => !ALLOWED_TYPES.includes(file.type),
    );

    if (invalidType) {
      setFileError("Only JPEG, PNG and WebP images are allowed.");
      event.target.value = "";
      return;
    }

    const oversizedFile = selectedFiles.find(
      (file) => file.size > MAX_FILE_SIZE,
    );

    if (oversizedFile) {
      setFileError("Each image must be 5 MB or smaller.");
      event.target.value = "";
      return;
    }

    previewUrlsRef.current.forEach((url) => URL.revokeObjectURL(url));

    const newPreviews = selectedFiles.map((file) => ({
      file,
      url: URL.createObjectURL(file),
    }));

    previewUrlsRef.current = newPreviews.map((item) => item.url);

    setFiles(selectedFiles);
    setPreviews(newPreviews);
    setFileError("");
    setUploadError("");

    event.target.value = "";
  }

  function removeFile(index) {
    const removedPreview = previews[index];

    if (removedPreview) {
      URL.revokeObjectURL(removedPreview.url);

      previewUrlsRef.current = previewUrlsRef.current.filter(
        (url) => url !== removedPreview.url,
      );
    }

    setFiles((current) => current.filter((_, i) => i !== index));
    setPreviews((current) => current.filter((_, i) => i !== index));
    setFileError("");
  }

  function handleReviewPrice(event) {
    event.preventDefault();

    setQuoteError("");
    setBookingError("");

    if (!hasSchedule) {
      setQuoteError("Select an appointment date and at least one available slot.");
      return;
    }
    if (!form.serviceAddress.trim() || !form.problemDescription.trim()) {
      setQuoteError("Enter a service address and a problem description.");
      return;
    }
    if (!hasMatchingQuote) return;
    const isUncertainRetry = submission.current?.signature === signature && submission.current.uncertain;
    if (!isUncertainRetry && isQuoteExpired(quote.expires_at)) {
      refreshQuote("The quote expired. Review the updated price before confirming.");
      return;
    }
    setReview({ token: quote.quote_token, date: availability.date, slotKey });
  }

  async function uploadBookingImages(bookingId) {
    if (!files.length || uploading.current || attachmentsUploaded) return;

    uploading.current = true;
    setUploadLoading(true);
    setUploadError("");

    try {
      await uploadCustomerBookingAttachments(bookingId, serviceId, files);

      setAttachmentsUploaded(true);
    } catch (error) {
      setUploadError(error.message || "Unable to upload images.");
    } finally {
      uploading.current = false;
      setUploadLoading(false);
    }
  }

  const ready = hasMatchingQuote && review?.token === quote.quote_token
    && review.date === availability.date && review.slotKey === slotKey && !fileError;

  async function handleConfirmBooking() {
    if (!ready || submitting.current) return;
    const previous = submission.current?.signature === signature ? submission.current : null;
    if (!previous?.uncertain && isQuoteExpired(quote.expires_at)) {
      refreshQuote("The quote expired. Review the updated price before confirming.");
      return;
    }
    const attempt = previous ?? { signature, key: crypto.randomUUID(), uncertain: false };
    submission.current = attempt;
    submitting.current = true;
    setBookingLoading(true);
    setBookingError("");

    try {
      const result = await createCustomerBooking(payload, attempt.key);
      setBooking(result);

      if (files.length) {
        await uploadBookingImages(result.booking_id);
      }
    } catch (error) {
      attempt.uncertain = !error.status || error.status >= 500;
      const unavailable = error.detail?.unavailable_slots;
      if (error.status === 409 && Array.isArray(unavailable)) {
        availability.refresh(unavailable);
        setReview(null);
        setBookingError(`${error.message} Review the refreshed slots before confirming again.`);
      } else if ([400, 409].includes(error.status) && /quote|quotation|price/i.test(error.message)) {
        refreshQuote(`${error.message} Review the updated price before confirming.`);
      } else {
        setBookingError(error.message);
      }
    } finally {
      submitting.current = false;
      setBookingLoading(false);
    }
  }

  function refreshQuote(message) {
    setReview(null);
    setQuoteError(message);
    setBookingError("");
    quoteRequest.retry();
  }

  if (isLoading) {
    return <main className="booking-page">Loading service...</main>;
  }

  if (!service) {
    return (
      <main className="booking-page">
        <p role="alert">{serviceError?.message || "Service not found."}</p>
        {serviceError && <button type="button" className="booking-secondary-button" onClick={retryService}>Retry service</button>}
        <Link to={landingPaths.customer}>Back to Home</Link>
      </main>
    );
  }

  if (booking) {
    return (
      <main className="booking-page">
        <section className="booking-success">
          <h1>Booking submitted successfully!</h1>
          <p>Your booking has been created with Pending status.</p>
          <p>Service: {service.service_name || "Booked service"}</p>
          <BookingSlotDisplay date={booking.appointment_date} slots={booking.slot_numbers} />
          <p>Total: {formatPrice(booking.final_total ?? booking.total_amount)}</p>

          {files.length > 0 && (
            <section className="booking-upload-result">
              {attachmentsUploaded ? (
                <p className="booking-upload-success">
                  Your problem images were uploaded successfully.
                </p>
              ) : uploadLoading ? (
                <p role="status">Uploading your problem images...</p>
              ) : (
                <>
                  <p className="booking-error" role="alert">
                    {uploadError || "Your booking was created, but image upload was not completed."}
                  </p>

                  <button
                    type="button"
                    className="booking-primary-button"
                    onClick={() => uploadBookingImages(booking.booking_id)}
                    disabled={uploadLoading}
                  >
                    Retry Image Upload
                  </button>
                </>
              )}
            </section>
          )}

          <Link to={landingPaths.customer} className="booking-primary-button">
            Back to Home
          </Link>
        </section>
      </main>
    );
  }

  return (
    <main className="booking-page">
      <Link to={`/services/${serviceId}`} className="booking-back">
        ← Back to service
      </Link>

      <div className="booking-layout">
        <section className="booking-form-card">
          <h1>Book This Service</h1>
          <p className="booking-subtitle">
            Provide your appointment details.
          </p>

          <div className="booking-service-summary">
            <h2>{service.service_name}</h2>
            <p>Provider: {service.provider_name || "Service provider"}</p>
            <strong>{formatPrice(service.price)} per slot</strong>
          </div>

          <form onSubmit={handleReviewPrice}>
            <fieldset className="booking-form-fields" disabled={bookingLoading}>
            <CustomerSlotPicker availability={availability} />

            <div className="booking-field">
              <label htmlFor="serviceAddress">Service address</label>
              <textarea
                id="serviceAddress"
                name="serviceAddress"
                rows="3"
                placeholder="Enter your complete service address"
                value={form.serviceAddress}
                onChange={handleChange}
                required
              />
            </div>

            <div className="booking-field">
              <label htmlFor="problemDescription">
                Describe your problem
              </label>
              <textarea
                id="problemDescription"
                name="problemDescription"
                rows="5"
                placeholder="Describe what you need help with..."
                value={form.problemDescription}
                onChange={handleChange}
                required
              />
            </div>

            <div className="booking-field">
              <label htmlFor="problemImages">
                Problem images (optional)
              </label>

              <input
                id="problemImages"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                multiple
                onChange={handleFileChange}
              />

              <p className="booking-muted">
                Upload up to 5 JPEG, PNG or WebP images. Maximum 5 MB per image.
              </p>

              {fileError && (
                <p className="booking-error" role="alert">
                  {fileError}
                </p>
              )}

              {previews.length > 0 && (
                <div className="booking-image-preview-grid">
                  {previews.map((preview, index) => (
                    <div className="booking-image-preview" key={preview.url}>
                      <img
                        src={preview.url}
                        alt={`Selected problem image ${index + 1}`}
                      />

                      <button
                        type="button"
                        onClick={() => removeFile(index)}
                        aria-label={`Remove ${preview.file.name}`}
                      >
                        Remove
                      </button>

                      <p>{preview.file.name}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <button
              type="submit"
              className="booking-primary-button"
              disabled={!hasMatchingQuote || bookingLoading || Boolean(fileError)}
            >
              {quoteRequest.isLoading ? "Calculating..." : "Review Price"}
            </button>
            </fieldset>
          </form>
        </section>

        <aside className="booking-price-card">
          <h2>Price Breakdown</h2>

          {quoteError && <p className="booking-error" role="alert">{quoteError}</p>}
          {bookingError && <p className="booking-error" role="alert">{bookingError}</p>}
          {quoteRequest.isLoading && <p role="status">Getting a quote…</p>}
          {quoteRequest.error && (
            <>
              <p className="booking-error" role="alert">{quoteRequest.error.message}</p>
              <button type="button" className="booking-secondary-button" onClick={quoteRequest.retry}>Retry price</button>
            </>
          )}
          {quote && (
            <>
              {!hasSchedule && <p className="booking-muted">Preliminary price for one slot.</p>}
              {quote.services.map((item) => (
                <div className="booking-price-row" key={item.service_id}>
                  <span>{item.service_name}</span>
                  <BookingServicePrice perSlot={item.price} slotCount={quote.slot_count} total={item.service_total} />
                </div>
              ))}

              <div className="booking-price-row">
                <span>Subtotal</span>
                <strong>{formatPrice(quote.subtotal)}</strong>
              </div>

              <div className="booking-price-row">
                <span>Platform fee</span>
                <strong>{formatPrice(quote.platform_fee)}</strong>
              </div>

              <div className="booking-price-row">
                <span>Tax</span>
                <strong>{formatPrice(quote.tax_amount)}</strong>
              </div>

              <div className="booking-total-row">
                <span>Estimated total</span>
                <strong>{formatPrice(quote.final_total ?? quote.total_amount)}</strong>
              </div>

              {hasSchedule && <BookingSlotDisplay date={availability.date} slots={availability.selectedSlots} />}

              <button
                type="button"
                className="booking-primary-button"
                onClick={handleConfirmBooking}
                disabled={!ready || bookingLoading}
              >
                {bookingLoading ? "Submitting..." : "Confirm Booking"}
              </button>

              <button
                type="button"
                className="booking-secondary-button"
                onClick={() => setReview(null)}
                disabled={bookingLoading}
              >
                Edit details
              </button>
            </>
          )}
        </aside>
      </div>
    </main>
  );
}
