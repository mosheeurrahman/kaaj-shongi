import MarketplaceListing from "./MarketplaceListing.jsx";
import { formatPrice } from "../utils/formatPrice.js";

export default function ServiceListing({ categories, categoryStatus, initialCategory, onViewService, onViewProvider }) {
  return (
    <MarketplaceListing
      type="services"
      categories={categories}
      categoryStatus={categoryStatus}
      initialCategory={initialCategory}
      renderItem={(service) => (
        <li key={service.service_id} className="service-card">
          <h3>{service.service_name}</h3>
          <p>{service.category_name}</p>
          {service.description?.trim() && <p>{service.description}</p>}
          <p><strong>Price {formatPrice(service.price)}</strong></p>
          <p>
            Provider{" "}
            <button
              className="service-link"
              type="button"
              onClick={(event) => onViewProvider(service.provider_id, event)}
            >
              {service.provider_name}
            </button>
          </p>
          {service.provider_address?.trim() && <p>{service.provider_address}</p>}
          <button
            className="refresh-button service-card-action"
            type="button"
            aria-label={`View details for ${service.service_name}`}
            onClick={(event) => onViewService(service.service_id, event)}
          >
            View details
          </button>
        </li>
      )}
    />
  );
}
