import { useCurrentTime } from "../../hooks/useCurrentTime.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import BookingActionNotice from "../../components/bookings/BookingActionNotice.jsx";
import BookingRequestError from "../../components/bookings/BookingRequestError.jsx";
import BookingHistoryTimeline from "../../components/bookings/BookingHistoryTimeline.jsx";
import BookingProgressTracker from "../../components/bookings/BookingProgressTracker.jsx";
import BookingScheduleHistory from "../../components/bookings/BookingScheduleHistory.jsx";
import BookingServicePrice from "../../components/bookings/BookingServicePrice.jsx";
import BookingSlotDisplay from "../../components/bookings/BookingSlotDisplay.jsx";
import BookingStatus from "../../components/bookings/BookingStatus.jsx";
import ProviderBookingActions from "../../components/bookings/ProviderBookingActions.jsx";
import ProviderBookingCompletion from "../../components/bookings/ProviderBookingCompletion.jsx";
import StatementForm from "../../components/bookings/StatementForm.jsx";
import BookingDisputes from "../../components/bookings/BookingDisputes.jsx";
import ProviderProgressActions from "../../components/bookings/ProviderProgressActions.jsx";
import ServiceAttachmentCarousel from "../../components/bookings/ServiceAttachmentCarousel.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { useBookingProgress } from "../../hooks/useBookingProgress.js";
import { useAuth } from "../../hooks/useAuth.js";
import { bookingPaths } from "../../routes/bookingPaths.js";
import {
  getBookingAttachments, getBookingCompletion, getBookingDetails, getBookingDisputes, getBookingHistory, isBookingId,
} from "../../services/bookingRequestService.js";
import { formatBookingAmount, formatBookingTime } from "../../utils/bookingFormatting.js";
import { isBookingAccessError, isScheduleBehind, matchingBookingProgress } from "../../utils/bookingAccess.js";
import "./ProviderBookingDetailsPage.css";

function ProviderBookedServices({ details, onAccessDenied }) {
  const { booking_id: bookingId, services } = details;
  const load = useCallback((signal) => getBookingAttachments(bookingId, signal), [bookingId]);
  const hasAttachments = services.some((service) => service.attachment_paths.length > 0);
  const { data, error, isLoading, retry } = useBookingRequest(hasAttachments ? load : null);
  useEffect(() => {
    if (isBookingAccessError(error)) onAccessDenied(error);
  }, [error, onAccessDenied]);
  const signedByService = new Map(
    data?.services.map((service) => [service.service_id, new Map(
      service.images.filter(({ url }) => /^https?:\/\//i.test(url)).map((image) => [image.path, image]),
    )]) ?? [],
  );

  return (
    <section className="booking-management__panel">
      <h2>Booked services</h2>
      {isLoading && <p role="status">Loading service attachments…</p>}
      {error && <BookingRequestError error={error} fallback="Could not retrieve service attachments." onRetry={retry} />}
      {services.map((service) => {
        const serviceName = service.service_name || "Service";
        const signedPaths = signedByService.get(service.service_id);
        const images = service.attachment_paths.map((path) => signedPaths?.get(path)).filter(Boolean);
        const hasMissingImages = Boolean(data) && images.length < service.attachment_paths.length;

        return (
          <article className="booking-management__service" key={service.id}>
            <div className="booking-management__section-heading">
              <h3>{serviceName}</h3>
              <BookingServicePrice perSlot={service.agreed_price} slotCount={details.slot_count} total={service.service_total} />
            </div>
            <p>{service.problem_description || "No problem description provided."}</p>
            {hasMissingImages && (
              <div className="booking-management__error">
                <p role="alert">{images.length ? "Some images are unavailable." : "The attached images are unavailable."}</p>
                <button type="button" className="booking-management__button" onClick={retry}>Retry images</button>
              </div>
            )}
            {(images.length > 0 || service.attachment_paths.length === 0) && (
              <ServiceAttachmentCarousel serviceName={serviceName} images={images} onRetry={retry} />
            )}
          </article>
        );
      })}
    </section>
  );
}

export default function ProviderBookingDetailsPage() {
  const { bookingId } = useParams();
  return <ProviderBookingDetails key={bookingId} bookingId={bookingId} />;
}

function ProviderBookingDetails({ bookingId }) {
  const now = useCurrentTime();
  const { search } = useLocation();
  const { accessToken } = useAuth();
  const [notice, setNotice] = useState(null);
  const [accessFailure, setAccessFailure] = useState(null);
  const [verified, setVerified] = useState(false);
  const [updatingProgress, setUpdatingProgress] = useState(false);
  const bookingHeading = useRef(null);
  const valid = isBookingId(bookingId);
  const recordedError = accessFailure?.accessToken === accessToken ? accessFailure?.error : null;
  const progress = useBookingProgress(valid && !recordedError ? bookingId : null);
  const progressAccessError = isBookingAccessError(progress.error) ? progress.error : null;
  const load = useCallback((signal) => getBookingDetails(bookingId, signal), [bookingId]);
  const { data: details, error, isLoading, retry } = useBookingRequest(
    valid && !recordedError && !progressAccessError ? load : null,
    { keepData: true, refreshKey: `${accessToken}:${progress.data?.schedule_revision ?? 0}` },
  );
  const loadHistory = useCallback((signal) => getBookingHistory(bookingId, signal), [bookingId]);
  const history = useBookingRequest(details && progress.error && !progressAccessError && !progress.data ? loadHistory : null);
  const bookingAccessError = recordedError ?? progressAccessError
    ?? (isBookingAccessError(error) ? error : null)
    ?? (isBookingAccessError(history.error) ? history.error : null);
  const scheduleBehind = isScheduleBehind(details, progress.data);
  const matchedProgress = matchingBookingProgress(details, progress.data);
  const status = verified ? "completed" : matchedProgress?.status ?? details?.status;
  const eligibility = matchedProgress?.provider_progress;
  const refreshKey = JSON.stringify([
    accessToken, status, matchedProgress?.activities.at(-1)?.activity_id, eligibility?.next_status, eligibility?.blocked_reason,
  ]);
  const loadCompletion = useCallback((signal) => getBookingCompletion(bookingId, signal), [bookingId]);
  const loadDisputes = useCallback((signal) => getBookingDisputes(bookingId, signal), [bookingId]);
  const canReadBooking = Boolean(details) && !bookingAccessError && !scheduleBehind;
  const awaitingOtp = status === "awaiting_otp";
  const completion = useBookingRequest(canReadBooking && awaitingOtp ? loadCompletion : null, { keepData: true, refreshKey, refreshIntervalMs: 15000 });
  const disputes = useBookingRequest(canReadBooking ? loadDisputes : null, {
    keepData: true,
    refreshKey: JSON.stringify([refreshKey, completion.data?.dispute_active]),
    refreshIntervalMs: awaitingOtp && completion.data?.dispute_active ? 60000 : 0,
  });
  const accessError = bookingAccessError ?? [completion.error, disputes.error].find(isBookingAccessError);
  const canResume = completion.data?.status === "awaiting_otp" && completion.data.rework_required
    && !completion.data.dispute_active && !completion.data.refund_referral;

  const denyAccess = useCallback((denied) => {
    setAccessFailure({ accessToken, error: denied });
  }, [accessToken]);

  const refreshCompletion = completion.retry;
  const refreshDisputes = disputes.retry;
  useEffect(() => {
    if (!canReadBooking || accessError) return;
    function refreshOnFocus() {
      if (awaitingOtp) refreshCompletion();
      refreshDisputes();
    }
    window.addEventListener("focus", refreshOnFocus);
    return () => window.removeEventListener("focus", refreshOnFocus);
  }, [canReadBooking, accessError, awaitingOtp, refreshCompletion, refreshDisputes]);

  if (!recordedError && accessError) denyAccess(accessError);

  function refreshBooking() {
    retry();
    history.retry();
    refreshCompletion();
    refreshDisputes();
    return progress.refresh();
  }

  function handleBookingResult(result) {
    setNotice({ ...result, bookingId });
    refreshBooking();
  }

  function handleVerified() {
    setVerified(true);
    setNotice({ message: "Verification successful. Booking completed.", bookingId });
    bookingHeading.current?.focus();
  }

  return (
    <div className="provider-booking-details-page booking-management">
      <BookingActionNotice notice={notice?.bookingId === bookingId ? notice : null} />
      <Link
        className="booking-management__back"
        to={{ pathname: bookingPaths.provider, search }}
      >
        ← Back to Bookings
      </Link>
      {!valid && <p role="alert">The booking reference is invalid.</p>}
      {!accessError && (isLoading || (scheduleBehind && !error)) && <p role="status">Loading booking details…</p>}
      {(accessError || error) && <BookingRequestError error={accessError ?? error} fallback="Could not load the booking details." onRetry={retry} />}
      {details && !accessError && !scheduleBehind && (
        <>
          <div className="booking-management__section-heading">
            <h1 ref={bookingHeading} tabIndex={-1}>Booking Details</h1>
            <BookingStatus status={status} />
          </div>
          <section className="booking-management__panel">
            <dl className="booking-management__facts">
              <div><dt>Created</dt><dd><time dateTime={details.created_at}>{formatBookingTime(details.created_at)}</time></dd></div>
              <div><dt>Appointment</dt><dd><BookingSlotDisplay date={details.appointment_date}
                slots={details.slot_numbers} detailed /></dd></div>
              <div><dt>Service address</dt><dd>{details.service_address}</dd></div>
            </dl>
            <ProviderBookingActions booking={details}
              key={details.booking_id}
              bookingId={details.booking_id}
              status={status}
              disabled={isLoading}
              returnFocusRef={bookingHeading}
              onResult={handleBookingResult}
              onAccessDenied={denyAccess}
            />
            <ProviderProgressActions bookingId={details.booking_id} status={status}
              eligibility={status !== "completed" ? eligibility : null}
              disabled={isLoading || Boolean(progress.error) || (awaitingOtp && (completion.isLoading || Boolean(completion.error) || !canResume))}
              onUpdated={refreshBooking} onBusyChange={setUpdatingProgress} onAccessDenied={denyAccess} returnFocusRef={bookingHeading} />
          </section>
          <BookingProgressTracker request={{ ...progress, data: matchedProgress }} />
          {awaitingOtp && <ProviderBookingCompletion bookingId={bookingId} request={completion}
            disabled={updatingProgress} onUpdated={refreshBooking} onVerified={handleVerified} onAccessDenied={denyAccess} />}
          <BookingDisputes request={disputes} className="booking-management__panel" onRefresh={refreshBooking}
            renderActions={(item) => item.status === "awaiting_provider_response" && (
              Date.parse(item.response_deadline) > now
                ? <StatementForm bookingId={bookingId} disputeId={item.dispute_id} onUpdated={refreshBooking}
                  disabled={disputes.isLoading || Boolean(disputes.error)} />
                : <p>Response deadline passed. Awaiting administrative review.</p>
            )} />
          <section className="booking-management__panel">
            <h2>Customer information</h2>
            <dl className="booking-management__facts">
              <div><dt>Name</dt><dd>{details.customer.name || "Customer"}</dd></div>
              <div><dt>Email</dt><dd>{details.customer.email}</dd></div>
              {details.customer.phone_no && <div><dt>Phone</dt><dd>{details.customer.phone_no}</dd></div>}
            </dl>
          </section>
          <ProviderBookedServices key={details.booking_id} details={details} onAccessDenied={denyAccess} />
          <section className="booking-management__panel">
            <h2>Price breakdown</h2>
            <dl className="booking-management__pricing">
              <div><dt>Service subtotal</dt><dd>{formatBookingAmount(details.subtotal)}</dd></div>
              <div><dt>Platform fee</dt><dd>{formatBookingAmount(details.platform_fee)}</dd></div>
              <div><dt>Tax amount</dt><dd>{formatBookingAmount(details.tax_amount)}</dd></div>
              <div><dt>Final total</dt><dd>{formatBookingAmount(details.final_total)}</dd></div>
            </dl>
          </section>
          {progress.error && !progress.data && <>
            <BookingScheduleHistory entries={details.schedule_history} className="booking-management__panel" />
            <BookingHistoryTimeline request={history} className="booking-management__panel" />
          </>}
        </>
      )}
    </div>
  );
}
