import { formatBookingAmount } from "../../utils/bookingFormatting.js";
import { Link } from "react-router-dom";
import "./ProviderServiceCard.css";

export default function ProviderServiceCard({ service, busy, onDeactivate, onReactivate, heading: Heading = "h3" }) {
  const { service_id: id, service_name: name, portfolio = [] } = service;
  const active = service.active !== false;
  const path = `/provider/services/${id}`;

  return (
    <article className="provider-service-card">
      {portfolio.length ? (
        <img loading="lazy" src={portfolio[0].file_location} alt={`${name} portfolio`} />
      ) : (
        <div className="provider-service-card__placeholder">No portfolio image</div>
      )}
      <div className="provider-service-card__content">
        <span>{service.category_name}</span>
        <Heading>{name}</Heading>
        <p>{service.description || "No description provided."}</p>
        <strong>{formatBookingAmount(service.price)}</strong>
        <small>{portfolio.length} portfolio {portfolio.length === 1 ? "image" : "images"}</small>
        <div className="provider-service-card__actions">
          <Link to={path}>View service</Link>
          {active && <Link to={`${path}/edit`}>Edit service</Link>}
          {active ? (
            <button className="provider-service-card__deactivate" type="button" disabled={busy} onClick={() => onDeactivate(id, name)}>
              {busy ? "Deactivating…" : "Deactivate"}
            </button>
          ) : (
            <button type="button" disabled={busy} onClick={() => onReactivate(id)}>
              {busy ? "Reactivating…" : "Reactivate"}
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
