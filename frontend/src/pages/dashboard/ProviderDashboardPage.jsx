
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  deleteJson,
  getJson,
  patchJson,
} from "../../services/api.js";
import { useAuth } from "../../hooks/useAuth.js";
import ProviderActiveBookings from "../../components/bookings/ProviderActiveBookings.jsx";
import "./ProviderDashboardPage.css";

function formatPrice(price) {
  const amount = Number(price);

  if (!Number.isFinite(amount)) return `৳${price}`;

  return `৳${amount.toLocaleString("en-BD", {
    maximumFractionDigits: 2,
  })}`;
}

export default function ProviderDashboardPage() {
  const { account } = useAuth();

  const [profile, setProfile] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [processingServiceId, setProcessingServiceId] = useState(null);

  const activeServices = (profile?.services || []).filter(
    (service) => service.active
  );

  const deactivatedServices = (profile?.services || []).filter(
    (service) => !service.active
  );

  async function loadProviderProfile() {
    try {
      const data = await getJson(
        "/api/provider/services/dashboard",
        { authenticated: true }
      );

      setProfile(data);
    } catch (err) {
      setError(err.message || "Unable to load your dashboard.");
    }
  }

  async function handleDeactivateService(serviceId, serviceName) {
    const confirmed = window.confirm(
      `Are you sure you want to deactivate "${serviceName}"?`
    );

    if (!confirmed) return;

    setProcessingServiceId(serviceId);
    setError("");

    try {
      await deleteJson(`/api/services/${serviceId}`, {
        authenticated: true,
      });

      await loadProviderProfile();
    } catch (err) {
      setError(err.message || "Unable to deactivate this service.");
    } finally {
      setProcessingServiceId(null);
    }
  }

  async function handleReactivateService(serviceId) {
    setProcessingServiceId(serviceId);
    setError("");

    try {
      await patchJson(
        `/api/provider/services/${serviceId}/reactivate`,
        {},
        { authenticated: true }
      );

      await loadProviderProfile();
    } catch (err) {
      setError(err.message || "Unable to reactivate this service.");
    } finally {
      setProcessingServiceId(null);
    }
  }

  useEffect(() => {
    if (!account?.id || account.role !== "provider") {
      setIsLoading(false);
      return;
    }

    let isCurrent = true;

    async function loadDashboard() {
      setIsLoading(true);
      setError("");

      try {
        const data = await getJson(
          "/api/provider/services/dashboard",
          { authenticated: true }
        );

        if (isCurrent) {
          setProfile(data);
        }
      } catch (err) {
        if (isCurrent) {
          setError(err.message || "Unable to load your dashboard.");
        }
      } finally {
        if (isCurrent) {
          setIsLoading(false);
        }
      }
    }

    loadDashboard();

    return () => {
      isCurrent = false;
    };
  }, [account?.id, account?.role]);

  if (account?.role !== "provider") {
    return null;
  }

  if (isLoading) {
    return (
      <main className="provider-dashboard">
        <p role="status">Loading your dashboard...</p>
      </main>
    );
  }

  if (error && !profile) {
    return (
      <main className="provider-dashboard">
        <p className="provider-dashboard__error" role="alert">
          {error}
        </p>
        <ProviderActiveBookings />
      </main>
    );
  }

  if (!profile) return null;

  function renderServiceCard(service, isActive) {
    const isProcessing = processingServiceId === service.service_id;

    return (
      <article
        className="provider-dashboard__service-card"
        key={service.service_id}
      >
        {service.portfolio?.length > 0 ? (
          <img
            className="provider-dashboard__service-image"
            src={service.portfolio[0].file_location}
            alt={`${service.service_name} portfolio`}
          />
        ) : (
          <div className="provider-dashboard__image-placeholder">
            No portfolio image
          </div>
        )}

        <div className="provider-dashboard__service-content">
          <span className="provider-dashboard__category">
            {service.category_name}
          </span>

          <h3>{service.service_name}</h3>

          <p className="provider-dashboard__description">
            {service.description || "No description provided."}
          </p>

          <strong className="provider-dashboard__price">
            {formatPrice(service.price)}
          </strong>

          <p className="provider-dashboard__portfolio-count">
            {service.portfolio?.length || 0} portfolio image(s)
          </p>

          <div className="provider-dashboard__actions">
            <Link
              to={`/provider/services/${service.service_id}`}
              className="provider-dashboard__view-link"
            >
              View Service
            </Link>

            {isActive ? (
              <>
                <Link
                  to={`/provider/services/${service.service_id}/edit`}
                  className="provider-dashboard__edit-link"
                >
                  Edit Service
                </Link>

                <button
                  type="button"
                  className="provider-dashboard__delete-button"
                  onClick={() =>
                    handleDeactivateService(
                      service.service_id,
                      service.service_name
                    )
                  }
                  disabled={isProcessing}
                >
                  {isProcessing ? "Deactivating..." : "Deactivate"}
                </button>
              </>
            ) : (
              <button
                type="button"
                className="provider-dashboard__reactivate-button"
                onClick={() =>
                  handleReactivateService(service.service_id)
                }
                disabled={isProcessing}
              >
                {isProcessing ? "Reactivating..." : "Reactivate"}
              </button>
            )}
          </div>
        </div>
      </article>
    );
  }

  return (
    <main className="provider-dashboard">
      <section className="provider-dashboard__welcome">
        <div>
          <p className="provider-dashboard__eyebrow">
            PROVIDER WORKSPACE
          </p>

          <h1>Welcome, {profile.name}</h1>

          <p>
            Manage your services and showcase your work to customers.
          </p>
        </div>
      </section>

      <section className="provider-dashboard__summary">
        <div className="provider-dashboard__summary-card">
          <span>Active Services</span>
          <strong>{activeServices.length}</strong>
        </div>
      </section>

      <ProviderActiveBookings />

      <section className="provider-dashboard__services">
        <div className="provider-dashboard__section-heading">
          <div>
            <h2>My Services</h2>
            <p>Manage the services you offer.</p>
          </div>

          <Link
            to="/services/create"
            className="provider-dashboard__create-button"
          >
            + Create Service
          </Link>
        </div>

        {error && (
          <p className="provider-dashboard__error" role="alert">
            {error}
          </p>
        )}

        <section className="provider-dashboard__service-section">
          <h2>Active Services ({activeServices.length})</h2>
          <p>Services currently visible to customers.</p>

          {activeServices.length === 0 ? (
            <div className="provider-dashboard__empty">
              <h3>No active services</h3>
              <p>You don't currently have any active services.</p>
            </div>
          ) : (
            <div className="provider-dashboard__service-grid">
              {activeServices.map((service) =>
                renderServiceCard(service, true)
              )}
            </div>
          )}
        </section>

        <section className="provider-dashboard__service-section">
          <h2>Deactivated Services ({deactivatedServices.length})</h2>
          <p>These services are hidden from customers.</p>

          {deactivatedServices.length === 0 ? (
            <div className="provider-dashboard__empty">
              <h3>No deactivated services</h3>
              <p>Your deactivated services will appear here.</p>
            </div>
          ) : (
            <div className="provider-dashboard__service-grid">
              {deactivatedServices.map((service) =>
                renderServiceCard(service, false)
              )}
            </div>
          )}
        </section>
      </section>
    </main>
  );
}
