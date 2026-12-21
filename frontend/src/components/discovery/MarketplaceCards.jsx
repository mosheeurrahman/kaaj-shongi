import { Link, useLocation } from "react-router-dom";
import VerifiedBadge from "../VerifiedBadge.jsx";
import { formatBookingAmount } from "../../utils/bookingFormatting.js";
import "./Marketplace.css";

function Rating({ item }) {
  return (
    <span className="msp-rating">
      {item.average_rating > 0
        ? `★ ${item.average_rating.toFixed(2)} (${item.review_count} ${item.review_count === 1 ? "review" : "reviews"})`
        : "No reviews yet"}
    </span>
  );
}

function ServiceCard({ service }) {
  const { pathname, search } = useLocation();
  return (
    <li className="msp-card">
      <span className="msp-badge">{service.category_name}</span>
      <h3>{service.service_name}</h3>
      <div className="msp-price">{formatBookingAmount(service.price)} per slot</div>
      {service.description && <p className="msp-desc">{service.description}</p>}
      <Link to={`/customer/providers/${service.provider_id}`} className="msp-link">
        {service.provider_name}{service.is_verified && <VerifiedBadge />}
      </Link>
      <Rating item={service} />
      {service.provider_address && <span className="msp-muted">{service.provider_address}</span>}
      {Number.isFinite(service.distance_km) && <span>{service.distance_km} km away</span>}
      <Link to={`/customer/services/${service.service_id}`}
        state={/\/search\/?$/.test(pathname) ? { searchReturn: search } : null}
        className="msp-btn msp-btn--outline msp-card-action">
        View details
      </Link>
    </li>
  );
}

function ProviderCard({ provider }) {
  const profile = `/customer/providers/${provider.id}`;
  const photo = provider.profile_pic_url || provider.profile_pic_path;
  return (
    <li className="msp-card">
      <div className="msp-identity">
        <span className="msp-avatar" aria-hidden="true">
          {provider.name.slice(0, 1).toUpperCase()}
          {/^https?:\/\//i.test(photo) && (
            <img src={photo} alt="" loading="lazy" onError={(event) => { event.currentTarget.hidden = true; }} />
          )}
        </span>
        <div>
          <h3><Link to={profile} className="msp-link">{provider.name}{provider.is_verified && <VerifiedBadge />}</Link></h3>
          <Rating item={provider} />
        </div>
      </div>
      <span className="msp-muted">
        {provider.address || "Address unavailable"}
        {Number.isFinite(provider.distance_km) && ` · ${provider.distance_km} km away`}
      </span>
      {provider.bio && <p className="msp-desc">{provider.bio}</p>}
      <span>{provider.service_count} {provider.service_count === 1 ? "service" : "services"}</span>
      {provider.service_names?.length > 0 && <span className="msp-muted">{provider.service_names.join(" · ")}</span>}
      {provider.min_price != null && (
        <div className="msp-price">
          {formatBookingAmount(provider.min_price)}
          {provider.max_price !== provider.min_price && ` – ${formatBookingAmount(provider.max_price)}`} per slot
        </div>
      )}
      <Link to={profile} className="msp-btn msp-btn--outline msp-card-action">View profile</Link>
    </li>
  );
}

export default function MarketplaceCards({ kind, result, empty, children }) {
  if (result.status === "loading") return <p role="status">Loading {kind}…</p>;
  if (result.status === "error") {
    return (
      <p role="alert" className="msp-error">
        Could not load {kind}. <button type="button" className="msp-btn msp-btn--outline" onClick={result.retry}>Retry</button>
      </p>
    );
  }
  if (!result.items.length) return <p role="status">{empty || `No matching ${kind} found.`}</p>;
  return children ?? (
    <ul className="msp-grid">
      {result.items.map((item) => kind === "services"
        ? <ServiceCard key={item.service_id} service={item} />
        : <ProviderCard key={item.id} provider={item} />)}
    </ul>
  );
}
