import { useCallback, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import BookingImagePicker from "../../components/bookings/BookingImagePicker.jsx";
import BookingServicePrice from "../../components/bookings/BookingServicePrice.jsx";
import BookingSlotDisplay from "../../components/bookings/BookingSlotDisplay.jsx";
import CustomerSlotPicker from "../../components/bookings/CustomerSlotPicker.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { useProviderAvailability } from "../../hooks/useProviderAvailability.js";
import { getServiceDetails } from "../../services/marketplaceService.js";
import { createCustomerBooking, getBookingQuote, uploadCustomerBookingAttachments } from "../../services/schedulingService.js";
import { landingPaths } from "../../routes/landingPath.js";
import { formatBookingAmount as formatPrice } from "../../utils/bookingFormatting.js";
import { isQuoteExpired } from "../../utils/bookingSchedule.js";
import "./CreateBookingPage.css";

export default function CreateBookingPage() {
  const { serviceId } = useParams();
  return <BookingCreation key={serviceId} serviceId={serviceId} />;
}

function BookingCreation({ serviceId }) {
  const loadService = useCallback((signal) => getServiceDetails(serviceId, signal), [serviceId]);
  const { data: service, isLoading, error: serviceError, retry: retryService } = useBookingRequest(loadService);
  const availability = useProviderAvailability({ providerId: service?.provider_id });
  const [form, setForm] = useState({
    serviceAddress: "",
    problemDescription: "",
  });

  const [files, setFiles] = useState([]);
  const [fileError, setFileError] = useState("");

  const [review, setReview] = useState(null);
  const [quoteError, setQuoteError] = useState("");
  const [quoting, setQuoting] = useState(false);
  const requesting = useRef(false);
  const quote = review?.quote;

  const [booking, setBooking] = useState(null);
  const [bookingLoading, setBookingLoading] = useState(false);
  const [bookingError, setBookingError] = useState("");

  const [uploadLoading, setUploadLoading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [attachmentsUploaded, setAttachmentsUploaded] = useState(false);

  const submission = useRef(null);
  const submitting = useRef(false);
  const uploading = useRef(false);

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

  function handleImageSelection(selectedFiles) {
    setFiles(selectedFiles);
    setUploadError("");
  }

  async function handleReviewPrice(event) {
    event.preventDefault();
    if (requesting.current || fileError) return;
    setQuoteError("");
    setBookingError("");
    const slots = availability.selectedSlots;
    if (!availability.validDate || !slots.length) {
      setQuoteError("Select an appointment date and at least one available slot.");
      return;
    }
    if (!form.serviceAddress.trim() || !form.problemDescription.trim()) {
      setQuoteError("Enter a service address and a problem description.");
      return;
    }

    const details = {
      appointment_date: availability.date,
      slot_numbers: slots,
      service_address: form.serviceAddress.trim(),
      services: [{ service_id: serviceId, problem_description: form.problemDescription.trim() }],
    };
    const signature = JSON.stringify(details);
    // A lost response must retry the exact original payload, including the signed quote.
    if (submission.current?.uncertain && submission.current.signature === signature) {
      setReview(submission.current);
      return;
    }

    requesting.current = true;
    setQuoting(true);
    try {
      const price = await getBookingQuote(serviceId, slots);
      if (!price?.quote_token || price.slot_count !== slots.length || isQuoteExpired(price.expires_at) ||
          price.services?.length !== 1 || price.services[0].service_id !== serviceId) {
        setQuoteError("This quote is invalid or expired. Please review the price again.");
        return;
      }
      setReview({
        signature, quote: price, key: crypto.randomUUID(),
        payload: { ...details, quote_token: price.quote_token },
      });
    } catch (error) {
      setQuoteError(error.message || "Could not retrieve the price. Please try again.");
    } finally {
      requesting.current = false;
      setQuoting(false);
    }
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

  function editDetails(message = "") {
    setReview(null);
    setQuoteError(message);
    setBookingError("");
  }

  async function handleConfirmBooking() {
    if (!review || submitting.current) return;
    if (!review.uncertain && isQuoteExpired(quote.expires_at)) {
      editDetails("The quote expired. Please review the price again.");
      return;
    }
    if (!review.uncertain && availability.data &&
        review.payload.slot_numbers.some((slot) => !availability.selectedSlots.includes(slot))) {
      editDetails("Availability changed. Select available slots and review the price again.");
      return;
    }
    submitting.current = true;
    setBookingLoading(true);
    setBookingError("");

    try {
      const result = await createCustomerBooking(review.payload, review.key);
      setBooking(result);

      if (files.length) {
        await uploadBookingImages(result.booking_id);
      }
    } catch (error) {
      if (!error.status || error.status >= 500) {
        const retry = { ...review, uncertain: true };
        submission.current = retry;
        setReview(retry);
      } else {
        submission.current = null;
      }
      const unavailable = error.detail?.unavailable_slots;
      if (error.status === 409 && Array.isArray(unavailable)) {
        availability.refresh(unavailable);
        editDetails(`${error.message} Review the refreshed slots before confirming again.`);
      } else if ([400, 409].includes(error.status) && /quote|quotation|price/i.test(error.message)) {
        editDetails(`${error.message} Review the updated price before confirming.`);
      } else {
        setBookingError(error.message);
      }
    } finally {
      submitting.current = false;
      setBookingLoading(false);
    }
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
      <Link to={`/customer/services/${serviceId}`} className="booking-back">
        ← Back to service
      </Link>

      {!review ? (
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
            <fieldset className="booking-form-fields" disabled={quoting}>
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

              <BookingImagePicker id="problemImages" label="Problem images (optional)" files={files}
                onChange={handleImageSelection} error={fileError} onError={setFileError} />

              {quoteError && <p className="booking-error" role="alert">{quoteError}</p>}
              <button
                type="submit"
                className="booking-primary-button"
                disabled={quoting || Boolean(fileError)}
              >
                {quoting ? "Calculating..." : "Review Price"}
              </button>
            </fieldset>
          </form>
        </section>
      ) : (
        <section className="booking-price-card">
          <h1>Price Breakdown</h1>
          <div className="booking-service-summary">
            <BookingSlotDisplay date={review.payload.appointment_date} slots={review.payload.slot_numbers} />
            <p><strong>Address</strong> {review.payload.service_address}</p>
            <p><strong>Problem</strong> {review.payload.services[0].problem_description}</p>
            {files.length > 0 && <p>Attachments: {files.map((file) => file.name).join(", ")}</p>}
          </div>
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
            <span>Total payable</span>
            <strong>{formatPrice(quote.final_total ?? quote.total_amount)}</strong>
          </div>

          {bookingError && <p className="booking-error" role="alert">{bookingError}</p>}
          <button type="button" className="booking-primary-button" onClick={handleConfirmBooking} disabled={bookingLoading}>
            {bookingLoading ? "Submitting..." : "Confirm Booking"}
          </button>
          <button type="button" className="booking-secondary-button" onClick={() => editDetails()} disabled={bookingLoading}>
            Edit Details
          </button>
        </section>
      )}
    </main>
  );
}
