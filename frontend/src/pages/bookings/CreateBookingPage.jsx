import { useCallback, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import BookingServices from "../../components/bookings/BookingServices.jsx";
import BookingServicePrice from "../../components/bookings/BookingServicePrice.jsx";
import BookingSlotDisplay from "../../components/bookings/BookingSlotDisplay.jsx";
import CustomerSlotPicker from "../../components/bookings/CustomerSlotPicker.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { useProviderAvailability } from "../../hooks/useProviderAvailability.js";
import { loadBookingSelection } from "../../services/marketplaceService.js";
import { createCustomerBooking, getBookingQuote, uploadCustomerBookingAttachments } from "../../services/schedulingService.js";
import { landingPaths } from "../../routes/landingPath.js";
import { formatBookingAmount as formatPrice } from "../../utils/bookingFormatting.js";
import { isQuoteExpired } from "../../utils/bookingSchedule.js";
import "./CreateBookingPage.css";

export default function CreateBookingPage() {
  const { serviceId } = useParams();
  const [params] = useSearchParams();
  const load = useCallback((signal) => loadBookingSelection(
    serviceId, params.get("provider"), params.getAll("service"), signal,
  ), [serviceId, params]);
  const { data: provider, isLoading, error, retry } = useBookingRequest(load);

  if (isLoading) return <main className="booking-page">Loading services...</main>;
  if (!provider) {
    return (
      <main className="booking-page">
        <p role="alert">{error?.message || "Service not found."}</p>
        <button type="button" className="booking-secondary-button" onClick={retry}>Retry</button>
        <Link to={landingPaths.customer}>Back to Home</Link>
      </main>
    );
  }
  return <BookingCreation provider={provider} />;
}

function newBookingItem({ service_id, service_name, price }) {
  return { service_id, service_name, price, description: "", files: [], fileError: "" };
}

function BookingCreation({ provider }) {
  const availability = useProviderAvailability({ providerId: provider.id });
  const [address, setAddress] = useState("");
  const [items, setItems] = useState(() => provider.selected.map(newBookingItem));
  const hasFileError = items.some((item) => item.fileError);
  const attachments = items.filter((item) => item.files.length);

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
  const [failedUploads, setFailedUploads] = useState([]);

  const submission = useRef(null);
  const submitting = useRef(false);
  const uploading = useRef(false);

  function changeItems(next) {
    setItems(next);
    setQuoteError("");
  }

  async function handleReviewPrice(event) {
    event.preventDefault();
    if (requesting.current || hasFileError || !items.length) return;
    setQuoteError("");
    setBookingError("");
    const slots = availability.selectedSlots;
    if (!availability.validDate || !slots.length) {
      setQuoteError("Select an appointment date and at least one available slot.");
      return;
    }
    if (!address.trim() || items.some((item) => !item.description.trim())) {
      setQuoteError("Enter an address and a description for each service.");
      return;
    }

    const details = {
      appointment_date: availability.date,
      slot_numbers: slots,
      service_address: address.trim(),
      services: items.map((item) => ({
        service_id: item.service_id, problem_description: item.description.trim(),
      })),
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
      const ids = items.map((item) => item.service_id);
      const price = await getBookingQuote(ids, slots, details.appointment_date);
      if (!price?.quote_token || price.slot_count !== slots.length || isQuoteExpired(price.expires_at) ||
          price.provider_id !== provider.id || price.services?.length !== ids.length ||
          ids.some((id, index) => price.services[index]?.service_id !== id)) {
        setQuoteError("This quote is invalid or expired. Please review the price again.");
        return;
      }
      setReview({
        signature, quote: price, key: crypto.randomUUID(),
        payload: { ...details, quote_token: price.quote_token },
      });
    } catch (error) {
      if (error.status === 409 || error.status === 422) {
        availability.refresh(error.detail?.unavailable_slots);
      }
      setQuoteError(error.message || "Could not retrieve the price. Please try again.");
    } finally {
      requesting.current = false;
      setQuoting(false);
    }
  }

  async function uploadBookingImages(bookingId, pending) {
    if (!pending.length || uploading.current) return;
    uploading.current = true;
    setUploadLoading(true);
    const failed = [];
    try {
      for (const item of pending) {
        try {
          await uploadCustomerBookingAttachments(bookingId, item.service_id, item.files);
        } catch (error) {
          failed.push(item);
          setUploadError(error.message || "Unable to upload images.");
        }
      }
      setFailedUploads(failed);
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

      await uploadBookingImages(result.booking_id, attachments);
    } catch (error) {
      if (!error.status || error.status >= 500) {
        const retry = { ...review, uncertain: true };
        submission.current = retry;
        setReview(retry);
      } else {
        submission.current = null;
      }
      const unavailable = error.detail?.unavailable_slots;
      if ((error.status === 409 && Array.isArray(unavailable)) || error.status === 422) {
        availability.refresh(unavailable);
        editDetails(`${error.message} Review the refreshed slots before confirming again.`);
      } else if ([400, 409].includes(error.status) && /quote|quotation|price|services are unavailable/i.test(error.message)) {
        editDetails(`${error.message} Review the updated price before confirming.`);
      } else {
        setBookingError(error.message);
      }
    } finally {
      submitting.current = false;
      setBookingLoading(false);
    }
  }

  if (booking) {
    return (
      <main className="booking-page">
        <section className="booking-success">
          <h1>Booking submitted successfully!</h1>
          <p>Your booking has been created with Pending status.</p>
          <p>{provider.name} · {items.map((item) => item.service_name).join(", ")}</p>
          <BookingSlotDisplay date={booking.appointment_date} slots={booking.slot_numbers} />
          <p>Total: {formatPrice(booking.final_total ?? booking.total_amount)}</p>

          {attachments.length > 0 && (
            <section className="booking-upload-result">
              {!uploadLoading && !failedUploads.length ? (
                <p className="booking-upload-success">
                  Your problem images were uploaded successfully.
                </p>
              ) : uploadLoading ? (
                <p role="status">Uploading your problem images...</p>
              ) : (
                <>
                  <p className="booking-error" role="alert">
                    {uploadError} Failed uploads: {failedUploads.map((item) => item.service_name).join(", ")}
                  </p>

                  <button
                    type="button"
                    className="booking-primary-button"
                    onClick={() => uploadBookingImages(booking.booking_id, failedUploads)}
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
      {provider.selected.length === 1 ? (
        <Link to={`/customer/services/${provider.selected[0].service_id}`} className="booking-back">
          ← Back to service
        </Link>
      ) : (
        <Link to={`/customer/providers/${provider.id}`} className="booking-back">
          ← Back to {provider.name}
        </Link>
      )}

      {!review ? (
        <section className="booking-form-card">
          <h1>Book with {provider.name}</h1>
          <p className="booking-subtitle">All selected services share one appointment and address.</p>
          <form onSubmit={handleReviewPrice}>
            <fieldset className="booking-form-fields" disabled={quoting}>
              <BookingServices providerId={provider.id} items={items} onChange={changeItems}
                onAdd={(service) => changeItems([...items, newBookingItem(service)])} />
              <CustomerSlotPicker availability={availability} />

              <div className="booking-field">
                <label htmlFor="serviceAddress">Service address</label>
                <textarea
                  id="serviceAddress"
                  name="serviceAddress"
                  rows="3"
                  placeholder="Enter your complete service address"
                  value={address}
                  onChange={(event) => { setAddress(event.target.value); setQuoteError(""); }}
                  required
                />
              </div>

              {quoteError && <p className="booking-error" role="alert">{quoteError}</p>}
              <button
                type="submit"
                className="booking-primary-button"
                disabled={quoting || hasFileError || !items.length}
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
            <p><strong>Provider</strong> {provider.name}</p>
          </div>
          {quote.services.map((item, index) => (
            <div className="booking-price-row booking-reviewed-service" key={item.service_id}>
              <div>
                <strong>{item.service_name}</strong>
                <p>{review.payload.services[index].problem_description}</p>
                {items[index].files.map((file, i) => <small key={i}>{file.name}</small>)}
              </div>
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
