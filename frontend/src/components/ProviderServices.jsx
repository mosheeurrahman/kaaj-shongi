import { useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/useAuth.js";
import { formatPrice } from "../utils/formatPrice.js";
import { formRequestErrors } from "../utils/formRequestErrors.js";
import PortfolioEditor from "./PortfolioEditor.jsx";
import ServiceEditor from "./ServiceEditor.jsx";

export default function ProviderServices({
  visible, categories, categoryStatus, retryCategories,
  portfolioOnly, portfolioServiceId, onOpenPortfolio,
}) {
  const { authenticatedRequest } = useAuth();
  const [result, setResult] = useState({ status: "loading", services: [] });
  const [revision, setRevision] = useState(0);
  const [editor, setEditor] = useState(null);
  const [confirmId, setConfirmId] = useState(null);
  const [portfolioId, setPortfolioId] = useState(portfolioServiceId);
  const [openedPortfolios, setOpenedPortfolios] = useState(portfolioServiceId ? [portfolioServiceId] : []);
  const [feedback, setFeedback] = useState(null);
  const [saving, setSaving] = useState(false);
  const mutation = useRef(false);
  const heading = useRef(null);

  useEffect(() => {
    if (visible) heading.current?.focus();
  }, [visible]);

  useEffect(() => {
    const controller = new AbortController();

    async function loadServices() {
      try {
        const services = await authenticatedRequest("/api/providers/me/services", {
          signal: controller.signal,
          cache: "no-store",
        });
        if (!Array.isArray(services)) throw new Error("Invalid service inventory response.");
        if (!controller.signal.aborted) setResult({ status: "loaded", services });
      } catch (error) {
        if (!controller.signal.aborted) {
          setResult((current) => ({ ...current, status: "error", message: formRequestErrors(error).message }));
        }
      }
    }

    void loadServices();
    return () => controller.abort();
  }, [authenticatedRequest, revision]);

  function refreshInventory() {
    setResult((current) => ({ ...current, status: "loading" }));
    setRevision((previous) => previous + 1);
  }

  function openEditor(service) {
    setFeedback(null);
    setConfirmId(null);
    setPortfolioId(null);
    setEditor({ service });
  }

  function togglePortfolio(serviceId) {
    setOpenedPortfolios((current) => current.includes(serviceId) ? current : [...current, serviceId]);
    setPortfolioId((current) => current === serviceId ? null : serviceId);
  }

  async function changeInventory(path, options, message) {
    if (mutation.current) return false;
    mutation.current = true;
    setSaving(true);
    setFeedback(null);
    try {
      await authenticatedRequest(path, options);
      setFeedback({ status: "success", message });
      refreshInventory();
      return true;
    } finally {
      mutation.current = false;
      setSaving(false);
    }
  }

  async function saveService(body) {
    const service = editor.service;
    const path = service ? `/api/services/${encodeURIComponent(service.service_id)}` : "/api/services";
    const saved = await changeInventory(
      path,
      { method: service ? "PUT" : "POST", body },
      service ? "Service updated." : "Service created.",
    );
    if (saved) setEditor(null);
  }

  async function changeServiceStatus(service) {
    const path = `/api/services/${encodeURIComponent(service.service_id)}`;
    const options = service.active ? { method: "DELETE" } : { method: "PUT", body: { active: true } };
    try {
      const saved = await changeInventory(path, options, service.active ? "Service deactivated." : "Service reactivated.");
      if (saved) setConfirmId(null);
    } catch (error) {
      setFeedback({ status: "error", message: formRequestErrors(error).message });
    }
  }

  return (
    <section className="service-listing provider-services" aria-labelledby="my-services-title" hidden={!visible}>
      <div className="provider-services-heading">
        <h2 id="my-services-title" ref={heading} tabIndex={-1}>{portfolioOnly ? "My Portfolio" : "My Services"}</h2>
        {!portfolioOnly && <button
          className="refresh-button service-search-button"
          type="button"
          onClick={() => openEditor(null)}
          disabled={saving || editor !== null || categories.length === 0}
        >
          Add service
        </button>}
      </div>

      {!portfolioOnly && categoryStatus === "loading" && <p role="status">Loading categories…</p>}
      {!portfolioOnly && categoryStatus === "error" && (
        <div>
          <p role="alert">Couldn’t load service categories.</p>
          <button className="refresh-button" type="button" onClick={retryCategories}>Retry categories</button>
        </div>
      )}
      {!portfolioOnly && categoryStatus === "loaded" && categories.length === 0 && <p>No active categories are available.</p>}
      {portfolioOnly && portfolioServiceId && result.status === "loaded" &&
        !result.services.some((service) => service.service_id === portfolioServiceId) &&
        <p role="status">That service isn’t in your inventory.</p>}
      {feedback && (
        <p className={feedback.status === "error" ? "account-error" : "provider-service-success"}
          role={feedback.status === "error" ? "alert" : "status"}
        >
          {feedback.message}
        </p>
      )}
      {editor && (
        <ServiceEditor
          service={editor.service}
          categories={categories}
          saving={saving}
          onSave={saveService}
          onCancel={() => setEditor(null)}
        />
      )}

      {result.status === "loading" && <p role="status">Loading your services…</p>}
      {result.status === "error" && (
        <div>
          <p role="alert">{result.message}</p>
          <button className="refresh-button" type="button" onClick={refreshInventory}>Retry inventory</button>
        </div>
      )}
      {result.status === "loaded" && result.services.length === 0 && <p role="status">You don’t have any services yet.</p>}
      {result.services.length > 0 && (
        <ul className="service-grid">
          {result.services.map((service) => {
            const category = categories.find(({ id }) => id === service.category_id);
            const confirming = confirmId === service.service_id;
            return (
              <li className="service-card" key={service.service_id}>
                <h3>{service.service_name}</h3>
                {!portfolioOnly && <p>{category?.name ?? "Category unavailable"}</p>}
                {!portfolioOnly && service.description?.trim() && <p>{service.description}</p>}
                <dl className="provider-summary provider-service-facts">
                  {!portfolioOnly && <div><dt>Price</dt><dd>{formatPrice(service.price)}</dd></div>}
                  <div><dt>Status</dt><dd>{service.active ? "Active" : "Inactive"}</dd></div>
                  {!portfolioOnly && service.included_details?.trim() && <div><dt>Included details</dt><dd>{service.included_details}</dd></div>}
                  {!portfolioOnly && service.excluded_details?.trim() && <div><dt>Excluded details</dt><dd>{service.excluded_details}</dd></div>}
                </dl>
                {confirming && <p>Deactivation hides this service from the marketplace. You can reactivate it later.</p>}
                <div className="account-actions">
                  {confirming ? (
                    <>
                      <button className="refresh-button" type="button" disabled={saving} onClick={() => changeServiceStatus(service)}>
                        Confirm deactivation
                      </button>
                      <button className="refresh-button" type="button" disabled={saving} onClick={() => setConfirmId(null)}>
                        Cancel
                      </button>
                    </>
                  ) : (
                    <>
                      {!portfolioOnly && <button className="refresh-button" type="button" disabled={saving || result.status !== "loaded" || editor !== null} onClick={() => openEditor(service)}>
                        Edit
                      </button>}
                      {!portfolioOnly && <button
                        className="refresh-button"
                        type="button"
                        disabled={saving || result.status !== "loaded" || editor !== null}
                        onClick={() => service.active ? setConfirmId(service.service_id) : changeServiceStatus(service)}
                      >
                        {service.active ? "Deactivate" : "Reactivate"}
                      </button>}
                      <button
                        className="refresh-button"
                        type="button"
                        aria-expanded={portfolioOnly ? portfolioId === service.service_id : undefined}
                        disabled={saving || result.status !== "loaded" || editor !== null}
                        onClick={() => portfolioOnly ? togglePortfolio(service.service_id) : onOpenPortfolio(service.service_id)}
                      >
                        {portfolioOnly && portfolioId === service.service_id ? "Close portfolio" : "Manage portfolio"}
                      </button>
                    </>
                  )}
                </div>
                {openedPortfolios.includes(service.service_id) && (
                  <PortfolioEditor
                    service={service}
                    visible={portfolioId === service.service_id}
                    disabled={saving || result.status !== "loaded"}
                  />
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
