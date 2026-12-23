
import { formatBookingAmount } from "../../utils/bookingFormatting.js";
import { refreshMarketplace } from "../../utils/marketplaceRefresh.js";
import VerifiedBadge from "../../components/VerifiedBadge.jsx";
import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { getServiceDetails, getServicePortfolio } from "../../services/marketplaceService.js";
import { getProviderService } from "../../services/providerService.js";
import { useAuth } from "../../hooks/useAuth.js";
import { getLandingPath, landingPaths } from "../../routes/landingPath.js";
import "./ServiceDetailsPage.css";

export default function ServiceDetailsPage() {
  const { serviceId } = useParams();
  const { account } = useAuth();

  const isProviderView = account?.role === "provider";

  const { state } = useLocation();
  const fromSearch = account?.role === "customer" && typeof state?.searchReturn === "string";
  const landingPath = fromSearch
    ? { pathname: "/customer/search", search: state.searchReturn }
    : getLandingPath(account?.role) ?? "/";
  let backLabel = "Back";
  if (fromSearch) backLabel = "Back to search";
  else if (landingPath === landingPaths.customer) backLabel = "Back to Home";
  else if (landingPath === landingPaths.provider) backLabel = "Back to Dashboard";

  const [service, setService] = useState(null);
  const [portfolio, setPortfolio] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;

    async function loadService(refreshing = false) {
      if (!refreshing) {
        setIsLoading(true);
        setService(null);
        setPortfolio([]);
      }
      setError("");

      try {
        if (refreshing && !isProviderView) {
          const latest = await getServiceDetails(serviceId, signal);
          if (!signal.aborted) setService(latest);
        } else if (isProviderView) {
          const serviceData = await getProviderService(serviceId, signal);

          if (!signal.aborted) {
            setService(serviceData);
            setPortfolio(
              Array.isArray(serviceData.portfolio)
                ? serviceData.portfolio
                : []
            );
          }
        } else {
          const [serviceData, portfolioData] = await Promise.all([
            getServiceDetails(serviceId, signal),
            getServicePortfolio(serviceId, signal),
          ]);

          if (!signal.aborted) {
            setService(serviceData);
            setPortfolio(Array.isArray(portfolioData) ? portfolioData : []);
          }
        }
      } catch (err) {
        if (!signal.aborted) {
          setError(err.message || "Unable to load service details.");
        }
      } finally {
        if (!signal.aborted) {
          setIsLoading(false);
        }
      }
    }

    const stop = refreshMarketplace(loadService);
    return () => {
      stop();
      controller.abort();
    };
  }, [serviceId, isProviderView]);

  if (isLoading) {
    return (
      <main className="catalog-page service-details-page">
        <p role="status">Loading service details...</p>
      </main>
    );
  }

  if (error) {
    return (
      <main className="catalog-page service-details-page">
        <p className="service-details-error" role="alert">{error}</p>
        <Link to={landingPath} replace={fromSearch} className="service-details-back">
          {backLabel}
        </Link>
      </main>
    );
  }

  if (!service) return null;

  return (
    <main className="catalog-page service-details-page">
      <Link to={landingPath} replace={fromSearch} className="service-details-back">
        ← {backLabel}
      </Link>

      <div className="service-details-layout">
        <section className="service-details-content">
          <div className="service-details-heading">
            {service.category_name && (
              <span className="service-details-category">
                {service.category_name}
              </span>
            )}

            <h1>{service.service_name}</h1>

            {isProviderView && (
              <p>
                Service status:{" "}
                <strong>
                  {service.active ? "Active" : "Deactivated"}
                </strong>
              </p>
            )}

            <p className="service-details-provider">
              Provided by <strong>{service.provider_name}{service.is_verified && <VerifiedBadge />}</strong>
            </p>
          </div>

          <section className="service-details-section service-details-portfolio">
            <h2>Portfolio / Previous Work</h2>

            {portfolio.length > 0 ? (
              <div className="service-details-gallery">
                {portfolio.map((image) => (
                  <a
                    key={image.id}
                    href={image.file_location}
                    target="_blank"
                    rel="noreferrer"
                    className="service-details-gallery-item"
                  >
                    <img
                      src={image.file_location}
                      alt={`${service.service_name} portfolio`}
                      loading="lazy"
                    />
                  </a>
                ))}
              </div>
            ) : (
              <p>No portfolio images available yet.</p>
            )}
          </section>

          <section className="service-details-section">
            <h2>About this service</h2>
            <p>{service.description || "No description provided."}</p>
          </section>

          {service.included_details && (
            <section className="service-details-section">
              <h2>What's included</h2>
              <p>{service.included_details}</p>
            </section>
          )}

          {service.excluded_details && (
            <section className="service-details-section">
              <h2>What's not included</h2>
              <p>{service.excluded_details}</p>
            </section>
          )}

          {service.provider_address && (
            <section className="service-details-section">
              <h2>Provider location</h2>
              <p>{service.provider_address}</p>
            </section>
          )}
        </section>

        <aside className="service-details-price-card">
          <p className="service-details-price-label">Service fee</p>
          <h2>{formatBookingAmount(service.price)}</h2>

          <p>
            Platform fee and applicable taxes will be included in
            your estimated total before booking confirmation.
          </p>

          {account?.role === "customer" && (
            <Link
              to={`/customer/services/${service.service_id}/book`}
              className="service-details-book-button"
            >
              Book This Service →
            </Link>
          )}
        </aside>
      </div>
    </main>
  );
}
