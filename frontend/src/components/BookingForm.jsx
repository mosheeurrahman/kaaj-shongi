import { useEffect, useId, useRef, useState } from "react";
import { useAuth } from "../auth/useAuth.js";
import { apiRequest } from "../services/api.js";
import { createBookingSubmission, EMPTY_BOOKING_SUBMISSION } from "../services/bookingSubmission.js";
import { prepareBookingDraft } from "../utils/bookingDraft.js";
import { isBookingQuoteExpired, isBookingQuoteResponse, matchesBookingQuote } from "../utils/bookingQuote.js";
import { formRequestErrors } from "../utils/formRequestErrors.js";
import BookingConfirmation from "./BookingConfirmation.jsx";
import BookingQuoteReview from "./BookingQuoteReview.jsx";

export default function BookingForm({ service, customerId, titleId, onBack, onBookingCreated, onRecoveryChange }) {
  const { user } = useAuth();
  const customerSessionId = user?.role === "customer" && user.user_id === customerId ? user.session_id : null;
  return (
    <CustomerBookingForm
      service={service}
      customerSessionId={customerSessionId}
      titleId={titleId}
      onBack={onBack}
      onBookingCreated={onBookingCreated}
      onRecoveryChange={onRecoveryChange}
    />
  );
}

function CustomerBookingForm({ service, customerSessionId, titleId, onBack, onBookingCreated, onRecoveryChange }) {
  const { authenticatedRequest } = useAuth();
  const id = useId();
  const heading = useRef(null);
  const form = useRef(null);
  const submission = useRef(null);
  const [catalog, setCatalog] = useState({ status: "loading", services: [] });
  const [attempt, setAttempt] = useState(0);
  const [descriptions, setDescriptions] = useState({ [service.service_id]: "" });
  const [appointment, setAppointment] = useState("");
  const [address, setAddress] = useState("");
  const [errors, setErrors] = useState({});
  const [requestError, setRequestError] = useState("");
  const [requesting, setRequesting] = useState(false);
  const [quote, setQuote] = useState(null);
  const [quoteSessionId, setQuoteSessionId] = useState(null);
  const [reviewDraft, setReviewDraft] = useState(null);
  const [bookingState, setBookingState] = useState(EMPTY_BOOKING_SUBMISSION);
  const [bookingSubmission] = useState(() => createBookingSubmission({
    request: authenticatedRequest,
    onChange(state) {
      setBookingState(state);
      onRecoveryChange(state.status === "submitting" || state.status === "uncertain");
    },
  }));
  const providerId = service.provider_id;
  const recovering = bookingState.status === "submitting" || bookingState.status === "uncertain";

  useEffect(() => {
    if (bookingState.status === "success") onBookingCreated();
  }, [bookingState.status, onBookingCreated]);

  useEffect(() => {
    heading.current?.focus();
  }, []);

  useEffect(() => () => submission.current?.abort(), [customerSessionId]);

  useEffect(() => {
    if (!customerSessionId) return;
    const controller = new AbortController();
    async function loadServices() {
      try {
        const profile = await apiRequest(`/api/marketplace/providers/${encodeURIComponent(providerId)}`, {
          signal: controller.signal,
          cache: "no-store",
        });
        if (profile?.id !== providerId || !Array.isArray(profile.services)) {
          throw new Error("Invalid provider services response.");
        }
        if (!controller.signal.aborted) setCatalog({ status: "loaded", services: profile.services });
      } catch (error) {
        if (!controller.signal.aborted) {
          setCatalog({ status: "error", services: [], message: formRequestErrors(error).message });
        }
      }
    }
    void loadServices();
    return () => controller.abort();
  }, [providerId, attempt, customerSessionId]);

  useEffect(() => {
    form.current?.querySelector('[aria-invalid="true"]')?.focus();
  }, [errors]);

  function selectService(serviceId, selected) {
    setQuote(null);
    setDescriptions((current) => {
      if (selected) return { ...current, [serviceId]: "" };
      const next = { ...current };
      delete next[serviceId];
      return next;
    });
  }

  async function requestQuote(draft) {
    if (!customerSessionId || submission.current || recovering || bookingState.status === "conflict") return;
    setRequestError("");
    const serviceIds = draft.services.map(({ service_id }) => service_id);
    const controller = new AbortController();
    submission.current = controller;
    setRequesting(true);
    try {
      const data = await authenticatedRequest("/api/bookings/quote", {
        method: "POST",
        body: { service_ids: serviceIds },
        signal: controller.signal,
      });
      if (!isBookingQuoteResponse(data, providerId, serviceIds)) {
        throw new Error("The API returned an invalid price quote.");
      }
      if (!controller.signal.aborted && bookingSubmission.reset()) {
        setQuote(data);
        setQuoteSessionId(customerSessionId);
        setReviewDraft(draft);
      }
    } catch (error) {
      if (!controller.signal.aborted) setRequestError(formRequestErrors(error).message);
    } finally {
      submission.current = null;
      setRequesting(false);
    }
  }

  function submit(event) {
    event.preventDefault();
    if (submission.current || reviewDraft || catalog.status !== "loaded") return;

    const { errors, draft } = prepareBookingDraft({ appointment, address, descriptions, services: catalog.services });
    setErrors(errors);
    setRequestError("");
    if (!draft) return;

    const serviceIds = draft.services.map(({ service_id }) => service_id);
    if (quoteSessionId === customerSessionId && matchesBookingQuote(quote, providerId, serviceIds) &&
        !isBookingQuoteExpired(quote.expires_at)) {
      setReviewDraft(draft);
    } else {
      void requestQuote(draft);
    }
  }

  function editDraft() {
    if (!bookingSubmission.reset()) return;
    if (bookingState.status === "error" || bookingState.status === "requote") setQuote(null);
    setReviewDraft(null);
    setRequestError("");
    heading.current?.focus();
  }

  const canReview = reviewDraft && quote;
  const quoteSessionChanged = quoteSessionId !== customerSessionId;

  if (!customerSessionId) {
    return (
      <div className="service-details">
        <h2 id={titleId} ref={heading} tabIndex={-1}>Booking details</h2>
        <p role="status">Sign in with the customer account that started this booking.</p>
        {recovering && <p>Sign back in to check the result of your booking request.</p>}
        <button className="refresh-button" type="button" onClick={onBack} disabled={recovering}>
          Back to Service Details
        </button>
      </div>
    );
  }

  if (bookingState.status === "success") {
    return <BookingConfirmation booking={bookingState.booking} titleId={titleId} onBack={onBack} />;
  }

  return (
    <div className="service-details booking-form">
      <button className="refresh-button" type="button" onClick={onBack} disabled={recovering}>Back to Service Details</button>
      <h2 id={titleId} ref={heading} tabIndex={-1}>Booking details</h2>
      <p>Choose services from {service.provider_name} and tell them what you need.</p>

      {catalog.status === "loading" && <p role="status">Loading services…</p>}
      {catalog.status === "error" && (
        <>
          <p role="alert" className="account-error">{catalog.message}</p>
          <button className="refresh-button" type="button" onClick={() => {
            setCatalog({ status: "loading", services: [] });
            setAttempt((previous) => previous + 1);
          }}>
            Retry services
          </button>
        </>
      )}
      {catalog.status === "loaded" && catalog.services.length === 0 && <p>This provider has no available services.</p>}
      {canReview && (
        <BookingQuoteReview
          quote={quote}
          draft={reviewDraft}
          providerName={service.provider_name}
          loading={requesting}
          error={requestError}
          bookingState={bookingState}
          quoteSessionChanged={quoteSessionChanged}
          onEdit={editDraft}
          onRefresh={() => requestQuote(reviewDraft)}
          onConfirm={() => bookingSubmission.confirm(reviewDraft, quote, providerId)}
          onRetry={bookingSubmission.retry}
        />
      )}
      {!canReview && catalog.status === "loaded" && catalog.services.length > 0 && (
        <form ref={form} onSubmit={submit} noValidate>
          {!catalog.services.some(({ service_id }) => service_id === service.service_id) && (
            <p role="status">The service you started with is unavailable. Choose another service from this provider.</p>
          )}
          <fieldset className="booking-service-options" disabled={requesting}>
            <legend>Select services</legend>
            {catalog.services.map(({ service_id, service_name }, index) => {
              const selected = Object.hasOwn(descriptions, service_id);
              const problemId = `${id}-problem-${index}`;
              return (
                <div className="booking-service-option" key={service_id}>
                  <label>
                    <input
                      type="checkbox"
                      checked={selected}
                      onChange={(event) => selectService(service_id, event.target.checked)}
                      aria-invalid={errors.services ? true : undefined}
                      aria-describedby={errors.services ? `${id}-services-error` : undefined}
                    />
                    {service_name}
                  </label>
                  {selected && (
                    <div className="account-field">
                      <label htmlFor={problemId}>Problem description for {service_name}</label>
                      <textarea
                        id={problemId}
                        value={descriptions[service_id]}
                        onChange={(event) => {
                          const description = event.target.value;
                          setDescriptions((current) => ({ ...current, [service_id]: description }));
                        }}
                        rows={3}
                        required
                        aria-invalid={errors[service_id] ? true : undefined}
                        aria-describedby={errors[service_id] ? `${problemId}-error` : undefined}
                      />
                      {errors[service_id] && <p className="account-error" id={`${problemId}-error`}>{errors[service_id]}</p>}
                    </div>
                  )}
                </div>
              );
            })}
            {errors.services && <p className="account-error" id={`${id}-services-error`}>{errors.services}</p>}
          </fieldset>

          <div className="account-fields">
            <div className="account-field">
              <label htmlFor={`${id}-appointment`}>Preferred appointment date and time</label>
              <input
                type="datetime-local"
                id={`${id}-appointment`}
                value={appointment}
                onChange={(event) => setAppointment(event.target.value)}
                required
                disabled={requesting}
                aria-invalid={errors.appointment ? true : undefined}
                aria-describedby={errors.appointment ? `${id}-time-zone ${id}-appointment-error` : `${id}-time-zone`}
              />
              <p id={`${id}-time-zone`}>Times use your device’s time zone.</p>
              {errors.appointment && <p className="account-error" id={`${id}-appointment-error`}>{errors.appointment}</p>}
            </div>
            <div className="account-field">
              <label htmlFor={`${id}-address`}>Service address</label>
              <textarea
                id={`${id}-address`}
                value={address}
                onChange={(event) => setAddress(event.target.value)}
                rows={2}
                autoComplete="street-address"
                required
                disabled={requesting}
                aria-invalid={errors.address ? true : undefined}
                aria-describedby={errors.address ? `${id}-address-error` : undefined}
              />
              {errors.address && <p className="account-error" id={`${id}-address-error`}>{errors.address}</p>}
            </div>
          </div>

          {requestError && <p className="account-error" role="alert">{requestError}</p>}
          {requesting && <p role="status">Requesting a price quote…</p>}
          <div className="account-actions">
            <button className="refresh-button service-search-button" type="submit" disabled={requesting}>
              {quote && !quoteSessionChanged && !isBookingQuoteExpired(quote.expires_at) ? "Review quote" : "Get total price"}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
