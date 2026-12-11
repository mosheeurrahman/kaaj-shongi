import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getJson } from "../../services/api.js";
import { useAuth } from "../../hooks/useAuth.js";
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

  useEffect(() => {
    if (!account?.id || account.role !== "provider") {
      setIsLoading(false);
      return;
    }

    let isCurrent = true;

    async function loadProviderProfile() {
      setIsLoading(true);
      setError("");

      try {
        const data = await getJson(
          `/api/marketplace/providers/${account.id}`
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

    loadProviderProfile();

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

  if (error) {
    return (
      <main className="provider-dashboard">
        <p className="provider-dashboard__error" role="alert">
          {error}
        </p>
      </main>
    );
  }

  if (!profile) return null;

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
          <strong>{profile.services.length}</strong>
        </div>
      </section>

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

        {profile.services.length === 0 ? (
          <div className="provider-dashboard__empty">
            <h3>No services yet</h3>
            <p>
              You haven't published any services.
              Your services will appear here once you create them.
            </p>
          </div>
        ) : (
          <div className="provider-dashboard__service-grid">
            {profile.services.map((service) => (
              <article
                className="provider-dashboard__service-card"
                key={service.service_id}
              >
                {service.portfolio.length > 0 ? (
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
                    {service.portfolio.length} portfolio image(s)
                  </p>

                  <Link
                    to={`/services/${service.service_id}`}
                    className="provider-dashboard__view-link"
                  >
                    View service →
                  </Link>
		 <Link
                  to={`/provider/services/${service.service_id}/edit`}
                  className="provider-dashboard__edit-link"
                 >
                  Edit Service →
                 </Link>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
