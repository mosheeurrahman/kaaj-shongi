import { useEffect, useRef, useState } from "react";
import { apiRequest } from "../services/api.js";
import { getDriveFolderUrl } from "../utils/driveFolderUrl.js";
import { formatPrice } from "../utils/formatPrice.js";

const LOADING_RESULT = { status: "loading", profile: null };

export default function ProviderProfile({ providerId, titleId, backLabel, onBack, onViewService }) {
  const [result, setResult] = useState(LOADING_RESULT);
  const [attempt, setAttempt] = useState(0);
  const heading = useRef(null);

  useEffect(() => {
    heading.current?.focus();
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    async function loadProfile() {
      try {
        const data = await apiRequest(`/api/marketplace/providers/${encodeURIComponent(providerId)}`, {
          signal: controller.signal,
          cache: "no-store",
        });
        if (data?.id !== providerId || !Array.isArray(data.services)) {
          throw new Error("Invalid provider profile response");
        }
        if (!controller.signal.aborted) {
          const { name, bio, address, services } = data;
          setResult({ status: "loaded", profile: { name, bio, address, services } });
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          const status = error?.status === 404 ? "not-found" : "error";
          setResult({ status, profile: null });
        }
      }
    }

    void loadProfile();
    return () => controller.abort();
  }, [providerId, attempt]);

  function retry() {
    setResult(LOADING_RESULT);
    setAttempt((previousAttempt) => previousAttempt + 1);
  }

  const { status, profile } = result;

  return (
    <div className="provider-profile">
      <button className="refresh-button" type="button" onClick={onBack}>{backLabel}</button>
      <h2 id={titleId} ref={heading} tabIndex={-1}>{profile?.name ?? "Provider profile"}</h2>

      {status === "loading" && <p role="status">Loading provider profile…</p>}
      {status === "not-found" && <p role="status">This provider profile was not found.</p>}
      {status === "error" && (
        <>
          <p role="alert">Couldn’t load this provider profile.</p>
          <button className="refresh-button" type="button" onClick={retry}>Try again</button>
        </>
      )}

      {profile && (
        <>
          {profile.bio?.trim() && <p className="service-details-text">{profile.bio}</p>}
          {profile.address?.trim() && (
            <dl className="provider-address">
              <dt>Address</dt>
              <dd>{profile.address}</dd>
            </dl>
          )}

          <h3>Available services</h3>
          {profile.services.length === 0 ? (
            <p>This provider has no available services.</p>
          ) : (
            <ul className="service-grid">
              {profile.services.map((service) => {
                const folders = (service.portfolio ?? [])
                  .map((folder) => ({ id: folder.id, url: getDriveFolderUrl(folder.folder_url) }))
                  .filter((folder) => folder.url);

                return (
                  <li className="service-card" key={service.service_id}>
                    <h4>{service.service_name}</h4>
                    {service.description?.trim() && <p>{service.description}</p>}
                    <p><strong>Price {formatPrice(service.price)}</strong></p>
                    <button
                      className="refresh-button service-card-action"
                      type="button"
                      aria-label={`View details for ${service.service_name}`}
                      onClick={(event) => onViewService(service.service_id, event)}
                    >
                      View details
                    </button>
                    {folders.length > 0 && (
                      <ul className="portfolio-links">
                        {folders.map((folder) => (
                          <li key={folder.id}>
                            <a
                              className="service-link"
                              href={folder.url}
                              target="_blank"
                              rel="noopener noreferrer"
                            >
                              Open portfolio folder (new tab)
                            </a>
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
