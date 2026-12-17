import { useId, useState } from "react";

const RADIUS_OPTIONS_KM = [2, 5, 10, 25, 50, 100];

/**
 * @param {{
 *   discoveryLocation: ReturnType<typeof import("../../hooks/useDiscoveryLocation.js").useDiscoveryLocation>,
 *   radiusKm: number,
 *   onRadiusChange: (radiusKm: number) => void
 * }} props
 */
export default function DiscoveryLocationControls({ discoveryLocation, radiusKm, onRadiusChange }) {
  const id = useId();
  const [address, setAddress] = useState("");
  const {
    location,
    isLocationFilterEnabled,
    status,
    error,
    useCurrentLocation,
    saveAddress,
    setLocationFilterEnabled,
  } = discoveryLocation;

  const isBusy = status === "locating" || status === "saving";
  const locationLabel = location?.source === "device" ? "Current device location" : location?.address;

  function handleAddressSubmit(event) {
    event.preventDefault();
    saveAddress(address);
  }

  return (
    <section className="discovery-location msp-filter-box" aria-labelledby={`${id}-heading`}>
      <h2 id={`${id}-heading`}>Nearby providers</h2>

      <div role="status">
        <p className="msp-status">{locationLabel ? `Selected location: ${locationLabel}` : "No location selected."}</p>
        {status === "locating" && <p className="msp-status">Getting your current location…</p>}
        {status === "saving" && <p className="msp-status">Finding and saving your address…</p>}
        {status === "success" && location?.source === "address" && <p className="msp-status">Address saved.</p>}
        {location?.source === "device" && <p className="msp-status">Device location is used for this visit.</p>}
      </div>

      {error && <p className="msp-error" role="alert">{error}</p>}

      <div className="discovery-location__actions">
        <button type="button" className="msp-btn msp-btn--outline" onClick={useCurrentLocation} disabled={isBusy}>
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
            onChange={(event) => setLocationFilterEnabled(event.target.checked)}
            disabled={!location || isBusy}
          />
          Filter providers by distance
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
    </section>
  );
}
