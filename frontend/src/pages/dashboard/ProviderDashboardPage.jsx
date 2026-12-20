import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import {
  deleteJson,
  getJson,
  patchJson,
} from "../../services/api.js";
import { useAuth } from "../../hooks/useAuth.js";
import ProviderActiveBookings from "../../components/bookings/ProviderActiveBookings.jsx";
import ProviderServiceCard from "../services/ProviderServiceCard.jsx";
import "./ProviderDashboardPage.css";

export default function ProviderDashboardPage() {
  const { account } = useAuth();
  const updateIdentity = useOutletContext();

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
          updateIdentity(data);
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
  }, [account?.id, account?.role, updateIdentity]);

  if (account?.role !== "provider") {
    return null;
  }

  // Bookings can load alongside the profile. Keep the list mounted when it arrives.
  if (!profile) {
    return (
      <main className="provider-dashboard">
        {isLoading ? (
          <p role="status">Loading your dashboard...</p>
        ) : (
          <p className="provider-dashboard__error" role="alert">{error}</p>
        )}
        <ProviderActiveBookings />
      </main>
    );
  }

  function renderServiceCard(service) {
    return (
      <ProviderServiceCard
        key={service.service_id}
        service={service}
        busy={processingServiceId === service.service_id}
        onDeactivate={handleDeactivateService}
        onReactivate={handleReactivateService}
      />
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
            to="/provider/services/create"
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
            <div className="provider-service-grid">
              {activeServices.map(renderServiceCard)}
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
            <div className="provider-service-grid">
              {deactivatedServices.map(renderServiceCard)}
            </div>
          )}
        </section>
      </section>
    </main>
  );
}
