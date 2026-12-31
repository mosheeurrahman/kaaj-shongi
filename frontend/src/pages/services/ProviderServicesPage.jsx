import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { getProviderProfile } from "../../services/marketplaceService.js";
import { useServiceStatus } from "../../hooks/useServiceStatus.js";
import { useAuth } from "../../hooks/useAuth.js";
import ProviderServiceCard from "./ProviderServiceCard.jsx";
import "./ProviderServicesPage.css";

export default function ProviderServicesPage() {
  const { account } = useAuth();
  const updateIdentity = useOutletContext();

  const [services, setServices] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  const { processingServiceId, handleDeactivateService } = useServiceStatus((serviceId) => {
    setServices((current) => current.filter((service) => service.service_id !== serviceId));
  }, setError);

  useEffect(() => {
    if (!account?.id || account.role !== "provider") {
      return;
    }

    const controller = new AbortController();
    const { signal } = controller;

    async function loadServices() {
      setIsLoading(true);
      setError("");

      try {
        const profile = await getProviderProfile(account.id, signal);

        if (!signal.aborted) {
          updateIdentity(profile);
          setServices(profile.services || []);
        }
      } catch (err) {
        if (!signal.aborted) {
          setError(err.message || "Unable to load your services.");
        }
      } finally {
        if (!signal.aborted) {
          setIsLoading(false);
        }
      }
    }

    loadServices();

    return () => {
      controller.abort();
    };
  }, [account?.id, account?.role, updateIdentity]);

  if (account?.role !== "provider") return null;

  if (isLoading) {
    return (
      <main className="catalog-page my-services">
        <p role="status">Loading your services...</p>
      </main>
    );
  }

  return (
    <main className="catalog-page my-services">
      <section className="my-services__heading">
        <div>
          <p className="my-services__eyebrow">PROVIDER WORKSPACE</p>
          <h1>My Services</h1>
          <p>View and manage all the services you offer.</p>
        </div>

        <Link
          to="/provider/services/create"
          className="my-services__create-button"
        >
          + Create Service
        </Link>
      </section>

      {error && (
        <p className="my-services__error" role="alert">
          {error}
        </p>
      )}

      {!error && services.length === 0 && (
        <section className="my-services__empty">
          <h2>No active services</h2>
          <p>
            You have no active services.
            Create your first service to showcase your work.
          </p>
          <Link to="/provider/services/create">
            Create your first service
          </Link>
        </section>
      )}

      {services.length > 0 && (
        <>
          <p className="my-services__count">
            {services.length} active service(s)
          </p>

          <section className="provider-service-grid">
            {services.map((service) => (
              <ProviderServiceCard
                key={service.service_id}
                service={service}
                heading="h2"
                busy={processingServiceId === service.service_id}
                onDeactivate={handleDeactivateService}
              />
            ))}
          </section>
        </>
      )}
    </main>
  );
}
