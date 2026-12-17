
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { deleteJson, getJson } from "../../services/api.js";
import { useAuth } from "../../hooks/useAuth.js";
import "./ProviderServicesPage.css";

function formatPrice(price) {
  const amount = Number(price);

  if (!Number.isFinite(amount)) return `৳${price}`;

  return `৳${amount.toLocaleString("en-BD", {
    maximumFractionDigits: 2,
  })}`;
}

export default function ProviderServicesPage() {
  const { account } = useAuth();

  const [services, setServices] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  const [deletingServiceId, setDeletingServiceId] = useState(null);

  async function handleDeleteService(serviceId, serviceName) {
    const confirmed = window.confirm(
    `Are you sure you want to delete "${serviceName}"?`
    );

    if (!confirmed) return;

    setDeletingServiceId(serviceId);
    setError("");

    try {
      await deleteJson(`/api/services/${serviceId}`, {
        authenticated: true,
      });

      setServices((currentServices) =>
        currentServices.filter(
          (service) => service.service_id !== serviceId
        )
      );
    } catch (err) {
      setError(err.message || "Unable to delete this service.");
    } finally {
      setDeletingServiceId(null);
    }
  }

  useEffect(() => {
    if (!account?.id || account.role !== "provider") {
      setIsLoading(false);
      return;
    }

    let isCurrent = true;

    async function loadServices() {
      setIsLoading(true);
      setError("");

      try {
        const profile = await getJson(
          `/api/marketplace/providers/${account.id}`
        );

        if (isCurrent) {
          setServices(profile.services || []);
        }
      } catch (err) {
        if (isCurrent) {
          setError(err.message || "Unable to load your services.");
        }
      } finally {
        if (isCurrent) {
          setIsLoading(false);
        }
      }
    }

    loadServices();

    return () => {
      isCurrent = false;
    };
  }, [account?.id, account?.role]);

  if (account?.role !== "provider") return null;

  if (isLoading) {
    return (
      <main className="my-services">
        <p role="status">Loading your services...</p>
      </main>
    );
  }

  return (
    <main className="my-services">
      <section className="my-services__heading">
        <div>
          <p className="my-services__eyebrow">PROVIDER WORKSPACE</p>
          <h1>My Services</h1>
          <p>View and manage all the services you offer.</p>
        </div>

        <Link
          to="/services/create"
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
          <h2>No services yet</h2>
          <p>
            You haven't published any services.
            Create your first service to showcase your work.
          </p>
          <Link to="/services/create">
            Create your first service
          </Link>
        </section>
      )}

      {!error && services.length > 0 && (
        <>
          <p className="my-services__count">
            {services.length} active service(s)
          </p>

          <section className="my-services__grid">
            {services.map((service) => (
              <article
                className="my-services__card"
                key={service.service_id}
              >
                {service.portfolio?.length > 0 ? (
                  <img
                    className="my-services__image"
                    src={service.portfolio[0].file_location}
                    alt={`${service.service_name} portfolio`}
                  />
                ) : (
                  <div className="my-services__placeholder">
                    No portfolio image
                  </div>
                )}

                <div className="my-services__content">
                  <span className="my-services__category">
                    {service.category_name}
                  </span>

                  <h2>{service.service_name}</h2>

                  <p className="my-services__description">
                    {service.description || "No description provided."}
                  </p>

                  <strong className="my-services__price">
                    {formatPrice(service.price)}
                  </strong>

                  <p className="my-services__portfolio-count">
                    {service.portfolio?.length || 0} portfolio image(s)
                  </p>

                  <Link
                    to={`/services/${service.service_id}`}
                    className="my-services__view-link"
                  >
                    View service →
                  </Link>
		 <Link
  		    to={`/provider/services/${service.service_id}/edit`}
                    className="my-services__edit-link"
                  >
                   Edit Service →
                </Link>
                <button
  type="button"
  className="my-services__delete-button"
  onClick={() =>
    handleDeleteService(service.service_id, service.service_name)
  }
  disabled={deletingServiceId === service.service_id}
>
  {deletingServiceId === service.service_id
    ? "Deleting..."
    : "Delete Service"}
</button>
                </div>
              </article>
            ))}
          </section>
        </>
      )}
    </main>
  );
}
