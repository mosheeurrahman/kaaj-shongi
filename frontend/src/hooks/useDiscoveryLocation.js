import { createContext, useContext, useEffect, useState } from "react";
import { getDiscoveryLocation } from "../services/marketplaceService.js";
import { hasCoordinates, hasLocation } from "../utils/location.js";

export const DiscoveryLocationContext = createContext(null);
export const RADIUS_OPTIONS_KM = [2, 5, 10, 25, 50, 100];

export function useDiscoveryLocation() {
  return useContext(DiscoveryLocationContext);
}

function readSelection(key) {
  try {
    const saved = JSON.parse(sessionStorage.getItem(key));
    return hasLocation(saved) ? saved : null;
  } catch {
    return null;
  }
}

export function useDiscoveryState(customerId, active, revision) {
  const key = `kaajshongi:discovery-pin:${customerId}`;
  const [temporary, setTemporary] = useState(() => readSelection(key));
  const [profile, setProfile] = useState(null);
  const [radiusKm, setRadiusKm] = useState(() => RADIUS_OPTIONS_KM.includes(temporary?.radiusKm) ? temporary.radiusKm : 10);
  const loaded = profile?.revision === revision;

  useEffect(() => {
    if (!active || loaded || temporary) return;
    const controller = new AbortController();
    getDiscoveryLocation(controller.signal).then((saved) => {
      if (!controller.signal.aborted) setProfile({ revision, location: hasCoordinates(saved) ? saved : null });
    }).catch(() => {
      if (!controller.signal.aborted) setProfile({ revision, error: "Could not load your saved location." });
    });
    return () => controller.abort();
  }, [active, loaded, temporary, revision]);

  useEffect(() => {
    try {
      if (temporary) sessionStorage.setItem(key, JSON.stringify({ ...temporary, radiusKm }));
      else sessionStorage.removeItem(key);
    } catch {
      // Keep the selection in memory if tab storage is unavailable.
    }
  }, [key, temporary, radiusKm]);

  return {
    origin: temporary ?? (loaded ? profile.location : null),
    restoring: !temporary && !loaded,
    error: !temporary && loaded ? profile.error : "",
    isTemporary: Boolean(temporary),
    selectLocation: setTemporary,
    updateSavedLocation: (location) => setProfile({ revision, location }),
    radiusKm,
    setRadiusKm,
  };
}
