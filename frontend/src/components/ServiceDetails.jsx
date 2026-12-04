import { useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/useAuth.js";
import { apiRequest } from "../services/api.js";
import { formatPrice } from "../utils/formatPrice.js";

const LOADING_RESULT = { status: "loading", service: null };

export default function ServiceDetails({ serviceId, titleId, backLabel, onBack, onViewProvider, onStartBooking }) {
  const { user } = useAuth();
  const [result, setResult] = useState(LOADING_RESULT);
  const [attempt, setAttempt] = useState(0);
  const heading = useRef(null);

  useEffect(() => {
    heading.current?.focus();
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    async function loadService() {
      try {
        const service = await apiRequest(`/api/services/${encodeURIComponent(serviceId)}`, {
          signal: controller.signal,
          cache: "no-store",
        });
        if (service?.service_id !== serviceId) {
          throw new Error("Invalid service details response");
        }
        if (!controller.signal.aborted) {
          setResult({ status: "loaded", service });
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          const status = error?.status === 404 ? "not-found" : "error";
          setResult({ status, service: null });
        }
      }
    }

    void loadService();
    return () => controller.abort();
  }, [serviceId, attempt]);

  function retry() {
    setResult(LOADING_RESULT);
    setAttempt((previousAttempt) => previousAttempt + 1);
  }

  const { status, service } = result;

  return (
    <div className="service-details">
      <button className="refresh-button" type="button" onClick={onBack}>
        {backLabel}
      </button>
      <h2 id={titleId} ref={heading} tabIndex={-1}>
        {service?.service_name ?? "Service details"}
      </h2>

      {status === "loading" && <p role="status">Loading service details…</p>}
      {status === "not-found" && <p role="status">This service is no longer available.</p>}
      {status === "error" && (
        <>
          <p role="alert">Couldn’t load service details.</p>
          <button className="refresh-button" type="button" onClick={retry}>Try again</button>
        </>
      )}

      {service && (
        <>
          <p className="service-details-text">{service.description?.trim() || "No description provided."}</p>

          <dl className="service-details-facts">
            <div>
              <dt>Price</dt>
              <dd><strong>{formatPrice(service.price)}</strong></dd>
            </div>
            <div>
              <dt>Category</dt>
              <dd>{service.category_name}</dd>
            </div>
            <div>
              <dt>Provider</dt>
              <dd>
                <button
                  className="service-link"
                  type="button"
                  onClick={(event) => onViewProvider(service.provider_id, event)}
                >
                  {service.provider_name}
                </button>
              </dd>
            </div>
            <div>
              <dt>Provider phone</dt>
              <dd>{service.provider_phone?.trim() || "Not provided"}</dd>
            </div>
            <div>
              <dt>Provider address</dt>
              <dd>{service.provider_address?.trim() || "Not provided"}</dd>
            </div>
          </dl>

          <h3>Included details</h3>
          <p className="service-details-text">{service.included_details?.trim() || "Not specified"}</p>
          <h3>Excluded details</h3>
          <p className="service-details-text">{service.excluded_details?.trim() || "Not specified"}</p>
          {user?.role === "customer" && service.active && (
            <div className="account-actions">
              <button
                className="refresh-button service-search-button"
                type="button"
                onClick={(event) => onStartBooking(service, user.user_id, event)}
              >
                Start booking
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
