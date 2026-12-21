import { createContext, useContext, useEffect, useRef, useState } from "react";
import { getDiscoveryLocation, saveDiscoveryLocation } from "../services/marketplaceService.js";

export const DiscoveryLocationContext = createContext(null);
export const RADIUS_OPTIONS_KM = [2, 5, 10, 25, 50, 100];

export function useDiscoveryLocation() {
  return useContext(DiscoveryLocationContext);
}

function storageKey(customerId) {
  return `kaajshongi:discovery-location:${customerId}`;
}

function filterPreferenceKey(customerId) {
  return `kaajshongi:discovery-filter-enabled:${customerId}`;
}

function readFilterPreference(customerId) {
  try {
    return sessionStorage.getItem(filterPreferenceKey(customerId)) !== "false";
  } catch {
    return true;
  }
}

function storeFilterPreference(customerId, enabled) {
  try {
    sessionStorage.setItem(filterPreferenceKey(customerId), String(enabled));
  } catch {
    // The preference still applies for this visit.
  }
}

function hasCoordinates(location) {
  const { latitude, longitude } = location ?? {};
  return Number.isFinite(latitude) && Math.abs(latitude) <= 90
    && Number.isFinite(longitude) && Math.abs(longitude) <= 180;
}

function readSavedLocation(customerId) {
  if (!customerId) return null;

  try {
    const location = JSON.parse(sessionStorage.getItem(storageKey(customerId)));
    if (hasCoordinates(location) && typeof location.address === "string" && location.address.trim()) {
      return { ...location, source: "address" };
    }
  } catch {
    // Discovery can proceed when session storage is unavailable.
  }

  return null;
}

function createState(customerId) {
  const location = readSavedLocation(customerId);
  return {
    location,
    enabled: Boolean(location) && readFilterPreference(customerId),
    restoring: !location,
    status: "idle",
    error: "",
  };
}

function getDeviceLocation() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("Device location is unavailable. Enter an address to find nearby providers."));
      return;
    }

    navigator.geolocation.getCurrentPosition(
      ({ coords: { latitude, longitude } }) => {
        resolve({ latitude, longitude, address: null, source: "device" });
      },
      ({ code }) => {
        const message = code === 1 ? "Location permission was denied."
          : code === 3 ? "Getting your location took too long."
          : "Your device could not determine its location.";
        reject(new Error(`${message} Try again or enter an address.`));
      },
      { timeout: 12000 },
    );
  });
}

// Mounted once per customer session. Only discovery routes need the saved address.
export function useDiscoveryState(customerId, active) {
  const [state, setState] = useState(() => createState(customerId));
  const [radiusKm, setRadiusKm] = useState(10);
  const pending = useRef(null);
  const { location, enabled, restoring, status, error } = state;

  useEffect(() => {
    if (!active || !restoring) return;
    const controller = new AbortController();
    getDiscoveryLocation(controller.signal)
      .then((saved) => {
        if (controller.signal.aborted || pending.current) return;
        const address = hasCoordinates(saved) ? { ...saved, source: "address" } : null;
        setState((previous) => ({
          ...previous, location: address, restoring: false, enabled: Boolean(address) && readFilterPreference(customerId),
        }));
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setState((previous) => ({
            ...previous, restoring: false, error: "Could not load your saved location. Select a location below.",
          }));
        }
      });
    return () => controller.abort();
  }, [active, customerId, restoring]);

  useEffect(() => () => pending.current?.abort(), []);

  function update(fields) {
    setState((previous) => ({ ...previous, ...fields }));
  }

  async function selectLocation(nextStatus, load) {
    if (!customerId || pending.current) return;

    const controller = new AbortController();
    pending.current = controller;
    update({ status: nextStatus, error: "", restoring: false });

    try {
      const selected = await load(controller.signal);
      if (controller.signal.aborted) return;
      if (!hasCoordinates(selected)) throw new Error("No valid coordinates were returned. Try again or enter another address.");

      if (selected.source === "address") {
        try {
          sessionStorage.setItem(storageKey(customerId), JSON.stringify(selected));
        } catch {
          // The selected address is still available for this visit.
        }
      }

      storeFilterPreference(customerId, true);
      update({ location: selected, enabled: true, status: "success" });
      return true;
    } catch (failure) {
      if (!controller.signal.aborted) {
        update({ status: "error", error: failure.message || "Could not set your location. Please try again." });
      }
    } finally {
      if (pending.current === controller) pending.current = null;
    }
  }

  function saveAddress(value) {
    if (!customerId || pending.current) return;

    const address = typeof value === "string" ? value.trim() : "";
    if (address.length < 3 || address.length > 500) {
      update({ status: "error", error: "Enter an address between 3 and 500 characters." });
      return;
    }

    return selectLocation("saving", async (signal) => {
      const saved = await saveDiscoveryLocation(address, signal);
      if (typeof saved?.address !== "string" || !saved.address.trim()) {
        throw new Error("The server did not return a saved address. Please try again.");
      }

      return { address: saved.address, latitude: saved.latitude, longitude: saved.longitude, source: "address" };
    });
  }

  function setLocationFilterEnabled(nextEnabled) {
    if (!customerId || !location || pending.current) return;

    const filterEnabled = Boolean(nextEnabled);
    storeFilterPreference(customerId, filterEnabled);
    update({ enabled: filterEnabled });
  }

  return {
    location,
    restoring,
    radiusKm,
    setRadiusKm,
    origin: enabled ? location : null,
    isLocationFilterEnabled: enabled,
    status,
    error,
    locateDevice: () => selectLocation("locating", getDeviceLocation),
    saveAddress,
    setLocationFilterEnabled,
  };
}
