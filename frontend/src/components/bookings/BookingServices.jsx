import { useCallback, useState } from "react";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { getProviderProfile } from "../../services/marketplaceService.js";
import { formatBookingAmount } from "../../utils/bookingFormatting.js";
import BookingImagePicker from "./BookingImagePicker.jsx";

export default function BookingServices({ providerId, items, onChange, onAdd }) {
  const [open, setOpen] = useState(false);
  const load = useCallback((signal) => getProviderProfile(providerId, signal), [providerId]);
  const { data, error, isLoading, retry } = useBookingRequest(open ? load : null);
  const selected = new Set(items.map((item) => item.service_id));
  const available = data?.id === providerId ? data.services : [];
  const choices = available.filter((service) => !selected.has(service.service_id));

  function update(id, fields) {
    onChange(items.map((item) => item.service_id === id ? { ...item, ...fields } : item));
  }

  return (
    <section className="booking-services" aria-label="Selected services">
      {items.map((item) => {
        const id = item.service_id;
        return (
          <section className="booking-service-summary" key={id}>
            <div className="booking-service-heading">
              <h2>{item.service_name}</h2>
              <button type="button" onClick={() => onChange(items.filter((other) => other.service_id !== id))}>
                Remove Service
              </button>
            </div>
            <p>{formatBookingAmount(item.price)} per slot</p>
            {data && !available.some((service) => service.service_id === id) && (
              <p role="alert">This service is no longer available. Remove it to continue.</p>
            )}
            <div className="booking-field">
              <label htmlFor={`problem-${id}`}>Describe your problem for {item.service_name}</label>
              <textarea id={`problem-${id}`} rows="3" required value={item.description}
                onChange={(event) => update(id, { description: event.target.value })} />
            </div>
            <BookingImagePicker label={`Images for ${item.service_name} (optional)`} files={item.files}
              onChange={(files) => update(id, { files, fileError: "" })}
              error={item.fileError} onError={(fileError) => update(id, { fileError })} />
          </section>
        );
      })}
      {!items.length && <p role="status">Choose at least one service to continue.</p>}
      <button className="booking-secondary-button" type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "Close service list" : "Add More Services"}
      </button>
      {open && (
        <div className="booking-choices">
          {isLoading && <p role="status">Loading available services…</p>}
          {error && <p role="alert">{error.message} <button type="button" onClick={retry}>Retry</button></p>}
          {data && !choices.length && <p>No additional services available.</p>}
          {choices.map((service) => (
            <button type="button" key={service.service_id}
              onClick={() => onAdd(service)}>
              Add {service.service_name} · {formatBookingAmount(service.price)} per slot
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
