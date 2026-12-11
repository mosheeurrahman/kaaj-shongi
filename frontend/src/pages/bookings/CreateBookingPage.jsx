import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getJson, postJson, postForm } from "../../services/api.js";
import { useAuth } from "../../hooks/useAuth.js";
import { landingPaths } from "../../routes/landingPath.js";
import "./CreateBookingPage.css";

const MAX_FILES = 5;
const MAX_FILE_SIZE = 5 * 1024 * 1024;
const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];

function formatPrice(value) {
  return `৳${Number(value).toLocaleString("en-BD", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function getMinimumDateTime() {
  const now = new Date();
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
  return now.toISOString().slice(0, 16);
}

export default function CreateBookingPage() {
  const { serviceId } = useParams();
  const { account } = useAuth();

  const [service, setService] = useState(null);
  const [isLoading, setIsLoading] = useState(true);

  const [form, setForm] = useState({
    appointmentAt: "",
    serviceAddress: "",
    problemDescription: "",
  });

  const [files, setFiles] = useState([]);
  const [previews, setPreviews] = useState([]);
  const [fileError, setFileError] = useState("");

  const [quote, setQuote] = useState(null);
  const [quoteLoading, setQuoteLoading] = useState(false);
  const [quoteError, setQuoteError] = useState("");

  const [booking, setBooking] = useState(null);
  const [bookingLoading, setBookingLoading] = useState(false);
  const [bookingError, setBookingError] = useState("");

  const [uploadLoading, setUploadLoading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [attachmentsUploaded, setAttachmentsUploaded] = useState(false);

  const idempotencyKeyRef = useRef(null);
  const requestPayloadRef = useRef(null);
  const previewUrlsRef = useRef([]);

  useEffect(() => {
    let isCurrent = true;

    async function loadService() {
      setIsLoading(true);

      try {
        const data = await getJson(`/api/services/${serviceId}`);
        if (isCurrent) setService(data);
      } catch (error) {
        if (isCurrent) setQuoteError(error.message);
      } finally {
        if (isCurrent) setIsLoading(false);
      }
    }

    loadService();

    return () => {
      isCurrent = false;
    };
  }, [serviceId]);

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

    setQuote(null);
    setQuoteError("");
    setBookingError("");
    idempotencyKeyRef.current = null;
    requestPayloadRef.current = null;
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

  async function handleGetQuote(event) {
    event.preventDefault();

    setQuoteError("");
    setBookingError("");

    if (new Date(form.appointmentAt).getTime() <= Date.now()) {
      setQuoteError("Please select a future appointment date and time.");
      return;
    }

    setQuoteLoading(true);

    try {
      const data = await postJson(
        "/api/bookings/quote",
        { service_ids: [serviceId] },
        { authenticated: true },
      );

      setQuote(data);
      idempotencyKeyRef.current = null;
      requestPayloadRef.current = null;
    } catch (error) {
      setQuoteError(error.message);
    } finally {
      setQuoteLoading(false);
    }
  }

  async function uploadBookingImages(bookingId) {
    if (!files.length || uploadLoading || attachmentsUploaded) return;

    setUploadLoading(true);
    setUploadError("");

    const formData = new FormData();
    formData.append("service_id", serviceId);

    files.forEach((file) => {
      formData.append("files", file);
    });

    try {
      await postForm(
        `/api/bookings/${bookingId}/attachments`,
        formData,
        { authenticated: true },
      );

      setAttachmentsUploaded(true);
    } catch (error) {
      setUploadError(error.message || "Unable to upload images.");
    } finally {
      setUploadLoading(false);
    }
  }

  async function handleConfirmBooking() {
    if (!quote || bookingLoading) return;

    if (new Date(quote.expires_at).getTime() <= Date.now()) {
      setQuoteError("Your price estimate has expired. Please review the price again.");
      setQuote(null);
      idempotencyKeyRef.current = null;
      requestPayloadRef.current = null;
      return;
    }

    if (!idempotencyKeyRef.current) {
      idempotencyKeyRef.current = crypto.randomUUID();
    }

    if (!requestPayloadRef.current) {
      requestPayloadRef.current = {
        appointment_at: new Date(form.appointmentAt).toISOString(),
        service_address: form.serviceAddress.trim(),
        services: [
          {
            service_id: serviceId,
            problem_description: form.problemDescription.trim(),
          },
        ],
        quote_token: quote.quote_token,
      };
    }

    setBookingLoading(true);
    setBookingError("");

    try {
      const result = await postJson(
        "/api/bookings",
        requestPayloadRef.current,
        {
          authenticated: true,
          headers: {
            "Idempotency-Key": idempotencyKeyRef.current,
          },
        },
      );

      setBooking(result);

      if (files.length) {
        await uploadBookingImages(result.booking_id);
      }
    } catch (error) {
      setBookingError(error.message);
    } finally {
      setBookingLoading(false);
    }
  }

  function refreshQuote() {
    setQuote(null);
    setQuoteError("");
    setBookingError("");
    idempotencyKeyRef.current = null;
    requestPayloadRef.current = null;
  }

  if (account?.role !== "customer") {
    return (
      <main className="booking-page">
        <p>Only customer accounts can create bookings.</p>
      </main>
    );
  }

  if (isLoading) {
    return <main className="booking-page">Loading service...</main>;
  }

  if (!service) {
    return (
      <main className="booking-page">
        <p role="alert">{quoteError || "Service not found."}</p>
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
          <p>Total: {formatPrice(booking.total_amount)}</p>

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
            <strong>{formatPrice(service.price)}</strong>
          </div>

          <form onSubmit={handleGetQuote}>
            <div className="booking-field">
              <label htmlFor="appointmentAt">
                Preferred appointment date and time
              </label>
              <input
                id="appointmentAt"
                name="appointmentAt"
                type="datetime-local"
                min={getMinimumDateTime()}
                value={form.appointmentAt}
                onChange={handleChange}
                required
              />
            </div>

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

            {quoteError && (
              <p className="booking-error" role="alert">{quoteError}</p>
            )}

            <button
              type="submit"
              className="booking-primary-button"
              disabled={quoteLoading || bookingLoading || Boolean(fileError)}
            >
              {quoteLoading ? "Calculating..." : "Review Price"}
            </button>
          </form>
        </section>

        <aside className="booking-price-card">
          <h2>Price Breakdown</h2>

          {!quote ? (
            <p className="booking-muted">
              Complete the booking details and select Review Price to see your estimated total.
            </p>
          ) : (
            <>
              {quote.services.map((item) => (
                <div className="booking-price-row" key={item.service_id}>
                  <span>{item.service_name}</span>
                  <strong>{formatPrice(item.price)}</strong>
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
                <strong>{formatPrice(quote.total_amount)}</strong>
              </div>

              {bookingError && (
                <p className="booking-error" role="alert">{bookingError}</p>
              )}

              <button
                type="button"
                className="booking-primary-button"
                onClick={handleConfirmBooking}
                disabled={bookingLoading}
              >
                {bookingLoading ? "Submitting..." : "Confirm Booking"}
              </button>

              <button
                type="button"
                className="booking-secondary-button"
                onClick={refreshQuote}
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
