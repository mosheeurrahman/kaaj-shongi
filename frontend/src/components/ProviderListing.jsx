import MarketplaceListing from "./MarketplaceListing.jsx";
import { formatPrice } from "../utils/formatPrice.js";

export default function ProviderListing({ categories, categoryStatus, initialCategory, onViewProvider }) {
  return (
    <MarketplaceListing
      type="providers"
      categories={categories}
      categoryStatus={categoryStatus}
      initialCategory={initialCategory}
      renderItem={(provider) => (
        <li key={provider.id} className="service-card">
          <h3>
            <button
              className="service-link"
              type="button"
              onClick={(event) => onViewProvider(provider.id, event)}
            >
              {provider.name}
            </button>
          </h3>
          {provider.bio?.trim() && <p>{provider.bio}</p>}
          {provider.address?.trim() && <p>{provider.address}</p>}
          <dl className="provider-summary">
            <div>
              <dt>Matching services</dt>
              <dd>{provider.service_count}</dd>
            </div>
            {provider.min_price != null && (
              <div>
                <dt>Minimum price</dt>
                <dd>{formatPrice(provider.min_price)}</dd>
              </div>
            )}
            {provider.max_price != null && (
              <div>
                <dt>Maximum price</dt>
                <dd>{formatPrice(provider.max_price)}</dd>
              </div>
            )}
          </dl>
        </li>
      )}
    />
  );
}
