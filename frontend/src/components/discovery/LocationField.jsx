import { lazy, Suspense, useState } from "react";
import { createPortal } from "react-dom";
import { hasCoordinates } from "../../utils/location.js";
import "./LocationPicker.css";

const LocationPicker = lazy(() => import("./LocationPicker.jsx"));

export default function LocationField({ value, onChange, disabled, business = false }) {
  const [trigger, setTrigger] = useState(null);
  return (
    <div className="location-field">
      {value?.address && <span>{value.address}</span>}
      <button type="button" disabled={disabled || Boolean(trigger)} onClick={(event) => setTrigger(event.currentTarget)}>
        {hasCoordinates(value) || value?.address ? "Change Location" : "Select Location"}
      </button>
      {business && <small>Your business address and pin are public on the marketplace.</small>}
      {trigger && createPortal(
        <Suspense fallback={<p role="status">Loading map…</p>}>
          <LocationPicker initial={value} trigger={trigger} onClose={() => setTrigger(null)}
            onConfirm={(point) => { setTrigger(null); onChange(point); }} />
        </Suspense>, document.body)}
    </div>
  );
}
