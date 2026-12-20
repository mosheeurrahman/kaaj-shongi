import VerifiedBadge from "../VerifiedBadge.jsx";
import { useEffect, useMemo } from "react";
import { Link } from "react-router-dom";
import { icon } from "leaflet";
import "leaflet/dist/leaflet.css";
import markerIconUrl from "leaflet/dist/images/marker-icon.png";
import markerRetinaIconUrl from "leaflet/dist/images/marker-icon-2x.png";
import markerShadowUrl from "leaflet/dist/images/marker-shadow.png";
import { MapContainer, Marker, Popup, TileLayer, useMap } from "react-leaflet";

const BOUNDS_OPTIONS = { maxZoom: 15, padding: [32, 32], animate: false };
const PROVIDER_ICON = icon({
  iconUrl: markerIconUrl,
  iconRetinaUrl: markerRetinaIconUrl,
  shadowUrl: markerShadowUrl,
  iconSize: [25, 41],
  iconAnchor: [12, 41],
  popupAnchor: [1, -34],
  shadowSize: [41, 41],
});

function hasCoordinates({ latitude, longitude }) {
  return Number.isFinite(latitude) && Math.abs(latitude) <= 90
    && Number.isFinite(longitude) && Math.abs(longitude) <= 180;
}

function FitProviderBounds({ bounds }) {
  const map = useMap();

  useEffect(() => {
    map.fitBounds(bounds, BOUNDS_OPTIONS);
  }, [map, bounds]);

  return null;
}

export default function ProviderDiscoveryMap({ providers = [] }) {
  const markers = useMemo(() => providers.filter(hasCoordinates).map((provider) => ({
    id: provider.id,
    name: provider.name,
    verified: provider.is_verified,
    position: [provider.latitude, provider.longitude],
  })), [providers]);
  const bounds = useMemo(() => markers.map(({ position }) => position), [markers]);

  if (markers.length === 0) {
    return (
      <p className="msp-status" role="status">
        {providers.length === 0
          ? "No providers to show on the map."
          : "The providers on this page don’t have map locations."}
      </p>
    );
  }

  return (
    <section className="discovery-map" aria-label="Provider map">
      <MapContainer
        className="discovery-map__canvas"
        bounds={bounds}
        boundsOptions={BOUNDS_OPTIONS}
        maxZoom={19}
        scrollWheelZoom={false}
      >
        <TileLayer
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
          attribution={'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}
        />
        <FitProviderBounds bounds={bounds} />
        {markers.map(({ id, name, position, verified }) => (
          <Marker key={id} position={position} icon={PROVIDER_ICON} alt={name}>
            <Popup>
              <strong>{name}{verified && <VerifiedBadge />}</strong>
              <br />
              <Link className="msp-link" to={`/customer/providers/${encodeURIComponent(id)}`}>
                View profile
              </Link>
            </Popup>
          </Marker>
        ))}
      </MapContainer>
      {markers.length < providers.length && (
        <p className="msp-status">Some providers on this page don’t have map locations.</p>
      )}
    </section>
  );
}
