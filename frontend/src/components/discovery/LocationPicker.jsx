import { useEffect, useRef, useState } from "react";
import { MapContainer, Marker, TileLayer, useMapEvents } from "react-leaflet";
import BookingConfirmationDialog from "../bookings/BookingConfirmationDialog.jsx";
import { reverseAddress, searchAddresses } from "../../services/locationService.js";
import { hasCoordinates } from "../../utils/location.js";
import { markerIcon, tiles } from "./mapAssets.js";

function Pin({ point, select }) {
  const map = useMapEvents({ click: ({ latlng }) => select(latlng) });
  useEffect(() => {
    map.invalidateSize();
    if (point) map.setView([point.latitude, point.longitude], Math.max(16, map.getZoom()), { animate: false });
  }, [map, point]);

  return point && <Marker icon={markerIcon} draggable position={[point.latitude, point.longitude]}
    eventHandlers={{ dragend: (event) => select(event.target.getLatLng()) }} />;
}

export default function LocationPicker({ initial, trigger, onClose, onConfirm }) {
  const [point, setPoint] = useState(hasCoordinates(initial) ? initial : null);
  const [address, setAddress] = useState(initial?.address || "");
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [tileError, setTileError] = useState(false);
  const pending = useRef(null);

  useEffect(() => () => pending.current?.abort(), []);

  function start(status) {
    pending.current?.abort();
    pending.current = new AbortController();
    setBusy(status);
    setError("");
    setMatches([]);
    return pending.current.signal;
  }

  async function search(event) {
    event.preventDefault();
    event.stopPropagation();
    if (busy || query.trim().length < 2) return;
    const signal = start("Searching…");
    try {
      const results = await searchAddresses(query.trim(), signal);
      if (signal.aborted) return;
      setMatches(results);
      if (!results.length) setError("No matches in Bangladesh. Try a nearby landmark.");
    } catch (failure) {
      if (!signal.aborted) setError(failure.message);
    } finally {
      if (!signal.aborted) setBusy("");
    }
  }

  function select({ lat, lng }) {
    if (point?.latitude === lat && point?.longitude === lng && address.trim()) {
      pending.current?.abort();
      setBusy("");
      setError("");
      return;
    }
    const signal = start("Finding the address…");
    const next = { latitude: lat, longitude: lng };
    setPoint(next);
    setAddress("");
    const timer = setTimeout(() => resolveAddress(next, signal), 250);
    signal.addEventListener("abort", () => clearTimeout(timer), { once: true });
  }

  async function resolveAddress(next, signal) {
    try {
      const result = await reverseAddress(next, signal);
      if (signal.aborted) return;
      setAddress(result.address || "");
      if (!result.address) setError("No street address found. Enter the address below.");
    } catch (failure) {
      if (signal.aborted) return;
      if (failure.status === 422) setPoint(null);
      setError(failure.status === 422 ? "Select a pin inside Bangladesh." : "Lookup failed. Enter the address manually.");
    } finally {
      if (!signal.aborted) setBusy("");
    }
  }

  function locate() {
    if (!navigator.geolocation) return setError("Device location unavailable. Search or tap the map.");
    const signal = start("Locating your device…");
    function failed({ code }) {
      if (signal.aborted) return;
      setBusy("");
      setError(code === 1 ? "Permission denied. Search or tap the map." : "Could not locate you. Search or tap the map.");
    }
    try {
      navigator.geolocation.getCurrentPosition(({ coords }) => {
        if (!signal.aborted) select({ lat: coords.latitude, lng: coords.longitude });
      }, failed, { timeout: 12000, enableHighAccuracy: true });
    } catch (failure) {
      failed(failure);
    }
  }

  return (
    <BookingConfirmationDialog className="location-picker" title="Choose a location in Bangladesh"
      trigger={trigger} onClose={onClose} closeLabel="Cancel" onSubmit={search}
      actions={<button type="button" className="location-confirm" disabled={!point || !address.trim() || !!busy}
        onClick={() => onConfirm({ address: address.trim(), latitude: point.latitude, longitude: point.longitude })}>
        Confirm Location
      </button>}>
      <div className="location-search">
        <input type="search" aria-label="Search address" placeholder="Area, road or landmark" maxLength={300}
          value={query} onChange={(event) => {
            setQuery(event.target.value);
            setMatches([]);
            if (busy === "Searching…") { pending.current.abort(); setBusy(""); }
          }} />
        <button className="booking-management__button" type="submit" disabled={!!busy || query.trim().length < 2}>Search</button>
      </div>
      {matches.length > 0 && <div className="location-matches">
        {matches.map((match, index) => <button key={index} type="button" onClick={() => {
          setPoint(match);
          setAddress(match.address);
          setMatches([]);
        }}>{match.address}</button>)}
      </div>}
      <button className="booking-management__button" type="button" disabled={!!busy} onClick={locate}>Use My Current Location</button>
      <MapContainer className="location-map" bounds={[[20.5, 88], [26.7, 92.7]]} maxZoom={19}>
        <TileLayer {...tiles} eventHandlers={{ tileerror: () => setTileError(true) }} />
        <Pin point={point} select={select} />
      </MapContainer>
      <small>{tileError ? "Some tiles are unavailable. Search or use your device location." : "Tap the map or drag the pin to adjust."}
        {" "}Powered by <a href="https://www.geoapify.com/" target="_blank" rel="noreferrer">Geoapify</a>
      </small>
      {busy && <p role="status">{busy}</p>}
      {error && <p role="alert">{error}</p>}
      <label>Full address
        <textarea rows={2} maxLength={500} value={address} disabled={!point || !!busy}
          placeholder="Include house, apartment and road details" onChange={(event) => setAddress(event.target.value)} />
      </label>
    </BookingConfirmationDialog>
  );
}
