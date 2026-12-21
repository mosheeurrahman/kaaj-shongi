import { useId, useState } from "react";

import { RADIUS_OPTIONS_KM, useDiscoveryLocation } from "../../hooks/useDiscoveryLocation.js";
import "./ProviderDiscovery.css";

export default function DiscoveryLocationControls({ radiusKm, onRadiusChange, onLocationChange }) {
  const discoveryLocation = useDiscoveryLocation();
  const id = useId();
  const [address, setAddress] = useState("");
  const {
    location,
    isLocationFilterEnabled,
    status,
    error,
    locateDevice,
    saveAddress,
    setLocationFilterEnabled,
  } = discoveryLocation;

  const isBusy = status === "locating" || status === "saving";
  const locationLabel = location?.source === "device" ? "Current device location" : location?.address;

  async function handleAddressSubmit(event) {
    event.preventDefault();
    const form = event.currentTarget;
    if (await saveAddress(address) && form.isConnected) onLocationChange?.(true);
  }

  async function handleDeviceLocation(event) {
    const button = event.currentTarget;
    if (await locateDevice() && button.isConnected) onLocationChange?.(true);
  }

  return (
    <details className="discovery-location">
      <summary>
        <span>{discoveryLocation.restoring ? "Checking location…" : locationLabel || "Choose your location"}
          {isLocationFilterEnabled && ` · Within ${radiusKm} km`}
        </span>
        <strong>{location ? "Change location" : "Set location"}</strong>
      </summary>
      <div role="status">
        {status === "locating" && <p className="msp-status">Getting your current location…</p>}
        {status === "saving" && <p className="msp-status">Finding and saving your address…</p>}
        {status === "success" && location?.source === "address" && <p className="msp-status">Address saved.</p>}
        {location?.source === "device" && <p className="msp-status">Device location is used for this visit.</p>}
      </div>

      {error && <p className="msp-error" role="alert">{error}</p>}

      <div className="discovery-location__actions">
        <button type="button" className="msp-btn msp-btn--outline" onClick={handleDeviceLocation} disabled={isBusy}>
          Use my current location
        </button>

        <form className="discovery-location__address" onSubmit={handleAddressSubmit}>
          <div className="msp-field">
            <label htmlFor={`${id}-address`}>Full address</label>
            <input
              id={`${id}-address`}
              type="text"
              autoComplete="street-address"
              value={address}
              onChange={(event) => setAddress(event.target.value)}
              minLength={3}
              maxLength={500}
              required
              disabled={isBusy}
            />
          </div>
          <button type="submit" className="msp-btn msp-btn--primary" disabled={isBusy}>
            Save address
          </button>
        </form>
      </div>

      <div className="discovery-location__filters">
        <label className="discovery-location__toggle">
          <input
            type="checkbox"
            checked={isLocationFilterEnabled}
            onChange={(event) => {
              setLocationFilterEnabled(event.target.checked);
              onLocationChange?.(event.target.checked);
            }}
            disabled={!location || isBusy}
          />
          Filter by distance
        </label>

        <div className="msp-field">
          <label htmlFor={`${id}-radius`}>Search radius</label>
          <select
            id={`${id}-radius`}
            value={radiusKm}
            onChange={(event) => onRadiusChange(Number(event.target.value))}
            disabled={!isLocationFilterEnabled || isBusy}
          >
            {RADIUS_OPTIONS_KM.map((radius) => <option key={radius} value={radius}>{radius} km</option>)}
          </select>
        </div>
      </div>
    </details>
  );
}
