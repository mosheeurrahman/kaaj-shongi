
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import BookingActionNotice from "../../components/bookings/BookingActionNotice.jsx";
import BookingHistoryTimeline from "../../components/bookings/BookingHistoryTimeline.jsx";
import BookingProgressTracker from "../../components/bookings/BookingProgressTracker.jsx";
import BookingRequestError from "../../components/bookings/BookingRequestError.jsx";
import BookingScheduleHistory from "../../components/bookings/BookingScheduleHistory.jsx";
import BookingServicePrice from "../../components/bookings/BookingServicePrice.jsx";
import BookingSlotDisplay from "../../components/bookings/BookingSlotDisplay.jsx";
import CustomerBookingActions from "../../components/bookings/CustomerBookingActions.jsx";
import CustomerBookingCompletion from "../../components/bookings/CustomerBookingCompletion.jsx";
import CustomerBookingDisputes from "../../components/bookings/CustomerBookingDisputes.jsx";
import CustomerBookingPayment from "../../components/bookings/CustomerBookingPayment.jsx";
import CustomerRescheduleModal from "../../components/bookings/CustomerRescheduleModal.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { useBookingProgress } from "../../hooks/useBookingProgress.js";
import { useAuth } from "../../hooks/useAuth.js";
import { bookingPaths, getCheckoutReturnState } from "../../routes/bookingPaths.js";
import { getBookingAttachments, getBookingCompletion, getBookingDisputes, getBookingHistory, isBookingId } from "../../services/bookingRequestService.js";
import { getCustomerBookingDetails, updateCustomerBooking } from "../../services/schedulingService.js";
import BookingStatus from "../../components/bookings/BookingStatus.jsx";
import { formatBookingAmount as formatPrice, formatBookingTime } from "../../utils/bookingFormatting.js";
import { canRescheduleBooking } from "../../utils/bookingSchedule.js";
import { isBookingAccessError, isScheduleBehind, matchingBookingProgress } from "../../utils/bookingAccess.js";
import { canSubmitBookingDispute } from "../../utils/customerBookingDisputes.js";
import "./CustomerBookingDetailsPage.css";

const paymentSummaryStatuses = ["accepted", "on_the_way", "in_progress", "awaiting_otp", "completed"];

export default function CustomerBookingDetailsPage() {
  const { bookingId } = useParams();
  const { search } = useLocation();
  const valid = isBookingId(bookingId);
  const progress = useBookingProgress(valid ? bookingId : null);
  if (!valid || isBookingAccessError(progress.error)) {
    return (
      <main className="booking-details-page">
        <BookingRequestError error={progress.error ?? { status: 422 }} />
        <Link to={{ pathname: bookingPaths.customer, search }}>Back to My Bookings</Link>
      </main>
    );
  }
  return <CustomerBookingDetails key={bookingId} bookingId={bookingId} progress={progress} />;
}

function CustomerBookingDetails({ bookingId, progress }) {
  const { search } = useLocation();
  const { accessToken } = useAuth();
  const returnState = getCheckoutReturnState(search);
  const bookingFilters = new URLSearchParams(search);
  bookingFilters.delete("checkout");
  const bookingsLocation = { pathname: bookingPaths.customer, search: bookingFilters.toString() };

  const [details, setDetails] = useState(null);
  const [images, setImages] = useState({});
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);
  const [isEditing, setIsEditing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [serviceAddress, setServiceAddress] = useState("");
  const [problemDescriptions, setProblemDescriptions] = useState({});
  const [attempt, setAttempt] = useState(0);
  const [notice, setNotice] = useState(null);
  const [isRescheduling, setIsRescheduling] = useState(false);
  const rescheduleTrigger = useRef(null);
  const focusAfterReschedule = useRef(false);
  const saving = useRef(false);
  const bookingHeading = useRef(null);
  const hasCurrentBooking = details?.booking.booking_id?.toLowerCase() === bookingId.toLowerCase();
  const revision = progress.data?.schedule_revision ?? 0;
  const scheduleBehind = isScheduleBehind(details?.booking, progress.data);
  const accessError = error?.accessToken === accessToken && isBookingAccessError(error?.cause) ? error.cause : null;
  const matchedProgress = hasCurrentBooking ? matchingBookingProgress(details.booking, progress.data) : null;
  const bookingStatus = (matchedProgress?.status ?? details?.booking.status)?.toLowerCase();
  const awaitingOtp = bookingStatus === "awaiting_otp";
  const canReadBooking = hasCurrentBooking && !scheduleBehind && !accessError;
  const latestActivity = matchedProgress?.activities.at(-1)?.activity_id;
  const loadCompletion = useCallback((signal) => getBookingCompletion(bookingId, signal), [bookingId]);
  const loadDisputes = useCallback((signal) => getBookingDisputes(bookingId, signal), [bookingId]);
  const completion = useBookingRequest(canReadBooking && awaitingOtp ? loadCompletion : null, {
    keepData: true, refreshIntervalMs: 15000, refreshKey: JSON.stringify([accessToken, latestActivity]),
  });
  const disputes = useBookingRequest(canReadBooking ? loadDisputes : null, {
    keepData: true, refreshIntervalMs: completion.data?.dispute_active ? 30000 : 0,
    refreshKey: JSON.stringify([
      accessToken, bookingStatus, latestActivity,
      Boolean(completion.data?.dispute_active), Boolean(completion.data?.rework_required), Boolean(completion.data?.refund_referral),
    ]),
  });
  const loadHistory = useCallback((signal) => getBookingHistory(bookingId, signal), [bookingId]);
  const history = useBookingRequest(hasCurrentBooking && !accessError && progress.error && !progress.data ? loadHistory : null);
  const actionNotice = notice?.bookingId === bookingId ? notice : null;
  const relatedAccessError = [history.error, completion.error, disputes.error].find(isBookingAccessError);

  const refreshCompletion = completion.retry;
  const refreshDisputes = disputes.retry;
  useEffect(() => {
    if (!canReadBooking || relatedAccessError) return;
    function refreshOnFocus() {
      if (awaitingOtp) refreshCompletion();
      refreshDisputes();
    }
    window.addEventListener("focus", refreshOnFocus);
    return () => window.removeEventListener("focus", refreshOnFocus);
  }, [canReadBooking, relatedAccessError, awaitingOtp, refreshCompletion, refreshDisputes]);

  const denyAccess = useCallback((cause) => {
    setDetails(null);
    setImages({});
    setServiceAddress("");
    setProblemDescriptions({});
    setIsEditing(false);
    setIsRescheduling(false);
    setError({ bookingId, cause, accessToken });
  }, [bookingId, accessToken]);

  useEffect(() => {
    if (accessError) return;
    const controller = new AbortController();

    async function loadBooking() {
      setIsLoading(true);
      setError(null);

      try {
        const [data, attachmentData] = await Promise.all([
          getCustomerBookingDetails(bookingId, controller.signal),
          getBookingAttachments(bookingId, controller.signal),
        ]);

        if (controller.signal.aborted) return;

        setDetails(data);
        const imageMap = {};

        for (const service of attachmentData.services || []) {
          imageMap[service.service_id] = service.images || [];
        }

        setImages(imageMap);
      } catch (err) {
        if (!controller.signal.aborted) {
          if (isBookingAccessError(err)) {
            denyAccess(err);
          } else {
            setError({ bookingId, cause: err });
          }
        }
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    }

    loadBooking();

    return () => controller.abort();
  }, [bookingId, attempt, revision, accessToken, accessError, denyAccess]);

  if (!accessError && relatedAccessError) denyAccess(relatedAccessError);

  useEffect(() => {
    if (hasCurrentBooking && !scheduleBehind && !isLoading && focusAfterReschedule.current) {
      bookingHeading.current?.focus();
      focusAfterReschedule.current = false;
    }
  }, [hasCurrentBooking, isLoading, scheduleBehind]);

  async function handleSave(event) {
    event.preventDefault();
    if (saving.current) return;
    setSaveError("");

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
      service_address: serviceAddress.trim(),
      problem_descriptions: details.services.map((service) => ({
        service_id: service.service_id,
        problem_description: problemDescriptions[service.service_id].trim(),
      })),
    };

    saving.current = true;
    setIsSaving(true);

    try {
      const updated = await updateCustomerBooking(bookingId, payload);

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
      if (isBookingAccessError(err)) denyAccess(err);
      else setSaveError(err.message || "Unable to update booking.");
    } finally {
      saving.current = false;
      setIsSaving(false);
    }
  }

  function refreshDisputeStatus() {
    refreshCompletion();
    refreshDisputes();
    progress.refresh();
  }

  function refreshBooking() {
    setIsLoading(true);
    setAttempt((previous) => previous + 1);
    history.retry();
    refreshDisputeStatus();
  }

  function handleBookingResult(result) {
    setNotice({ ...result, bookingId });
    refreshBooking();
  }

  function handleRescheduleSuccess(updated) {
    focusAfterReschedule.current = true;
    setIsRescheduling(false);
    setDetails(null);
    handleBookingResult({
      message: updated.status === "pending" && (matchingBookingProgress(details.booking, progress.data)?.status ?? details.booking.status) === "accepted"
        ? "Appointment rescheduled. The booking is pending provider approval."
        : "Appointment rescheduled.",
    });
  }

  const bookingError = accessError ?? relatedAccessError
    ?? (error?.bookingId === bookingId && !isBookingAccessError(error.cause) ? error.cause : null);

  if ((!hasCurrentBooking || scheduleBehind) && !bookingError) {
    return (
      <main className="booking-details-page">
        <BookingActionNotice notice={actionNotice} />
        <p role="status">Loading booking details...</p>
      </main>
    );
  }

  if (bookingError) {
    return (
      <main className="booking-details-page">
        <BookingActionNotice notice={actionNotice} />
        <BookingRequestError error={bookingError} fallback="Unable to load booking details."
          onRetry={() => setAttempt((value) => value + 1)} />
        <Link to={bookingsLocation}>Back to My Bookings</Link>
      </main>
    );
  }

  const status = completion.data?.status === "completed" ? "completed" : bookingStatus;
  const booking = {
    ...details.booking,
    status,
  };
  const canEdit = status === "pending";
  const showPayment = paymentSummaryStatuses.includes(status) || Boolean(returnState);
  // Returning from the image picker triggers a focus refresh. Keep the form mounted.
  const canReport = canSubmitBookingDispute(status, completion.data, disputes.data?.disputes);
  if (isEditing && !canEdit) setIsEditing(false);

  return (
    <main className="booking-details-page">
      <Link to={bookingsLocation} className="booking-details-back">
        ← Back to My Bookings
      </Link>
      <BookingActionNotice notice={actionNotice} />

      <div className="booking-details-heading">
        <h1 ref={bookingHeading} tabIndex={-1}>Booking Details</h1>

        <div className="booking-details-heading-actions">
          <BookingStatus status={status} />
          {canRescheduleBooking(booking) && (
            <button type="button" ref={rescheduleTrigger} className="booking-management__button"
              disabled={isLoading || isEditing || isSaving} onClick={() => setIsRescheduling(true)}>Reschedule</button>
          )}
          <CustomerBookingActions
            key={booking.booking_id}
            bookingId={booking.booking_id}
            status={status}
            disabled={isLoading || isEditing || isSaving}
            returnFocusRef={bookingHeading}
            onResult={handleBookingResult}
            onAccessDenied={denyAccess}
          />
        </div>
      </div>

      <BookingProgressTracker request={{ ...progress, data: matchedProgress }} customer />
      {status === "awaiting_otp" && <CustomerBookingCompletion request={completion}
        latestDispute={disputes.data?.disputes[0]} onRefresh={refreshDisputeStatus} />}
      {showPayment && <CustomerBookingPayment key={returnState || "booking"} bookingId={bookingId}
        bookingStatus={status} onUpdated={refreshDisputeStatus} accessToken={accessToken} returnState={returnState} />}

      <div className="booking-details-grid">
        <section className="booking-details-card">
          <h2>Appointment Information</h2>
          <BookingSlotDisplay date={booking.appointment_date} slots={booking.slot_numbers} detailed />

          {isEditing ? (
            <form onSubmit={handleSave}>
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
                <span>Service address</span>
                <strong>{booking.service_address}</strong>
              </div>

              <div className="booking-details-info">
                <span>Booking requested</span>
                <strong>{formatBookingTime(booking.created_at)}</strong>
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
                <BookingServicePrice perSlot={service.agreed_price} slotCount={booking.slot_count} total={service.service_total} />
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
                setServiceAddress(booking.service_address || "");
                setProblemDescriptions(Object.fromEntries(
                  details.services.map((service) => [service.service_id, service.problem_description || ""]),
                ));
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

        {!showPayment && <section className="booking-details-card booking-details-pricing">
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
            <strong>{formatPrice(details.final_total ?? details.total_amount)}</strong>
          </div>
        </section>}

        {progress.error && !progress.data && <>
          <BookingScheduleHistory entries={booking.schedule_history} className="booking-details-card" />
          <BookingHistoryTimeline request={history} className="booking-details-card" heading="Status History" />
        </>}
      </div>
      <CustomerBookingDisputes bookingId={bookingId} request={disputes} canReport={canReport}
        completionUnavailable={completion.isLoading || Boolean(completion.error)}
        awaitingOtp={awaitingOtp} onUpdated={refreshBooking} />
      {isRescheduling && canRescheduleBooking(booking) && <CustomerRescheduleModal
        key={details.booking.schedule_history.length} details={{ ...details, booking }} triggerRef={rescheduleTrigger}
        onClose={() => setIsRescheduling(false)} onSuccess={handleRescheduleSuccess} onAccessDenied={denyAccess} />}
    </main>
  );
}
