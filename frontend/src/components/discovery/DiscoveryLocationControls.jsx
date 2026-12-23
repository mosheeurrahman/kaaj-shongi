import { RADIUS_OPTIONS_KM, useDiscoveryLocation } from "../../hooks/useDiscoveryLocation.js";
import LocationField from "./LocationField.jsx";
import "./ProviderDiscovery.css";

export default function DiscoveryLocationControls({ radiusKm, onRadiusChange, onLocationChange, disabled }) {
  const { origin, restoring, error, isTemporary, selectLocation } = useDiscoveryLocation();

  function change(point) {
    selectLocation(point);
    onLocationChange?.();
  }

  return (
    <section className="discovery-location" aria-label="Search location">
      <div>
        <strong>{restoring ? "Checking your location…" : isTemporary ? "Search location for this tab" :
          origin ? "Searching near your profile location" : "Select a location to search nearby"}</strong>
        {error && <p role="alert">{error}</p>}
        <LocationField value={origin} onChange={change} disabled={restoring || disabled} />
      </div>
      <label>Search radius
        <select value={radiusKm} disabled={!origin || disabled} onChange={(event) => onRadiusChange(Number(event.target.value))}>
          {RADIUS_OPTIONS_KM.map((radius) => <option key={radius} value={radius}>{radius} km</option>)}
        </select>
      </label>
      {isTemporary && <button type="button" disabled={disabled} onClick={() => change(null)}>Use profile location</button>}
    </section>
  );
}
