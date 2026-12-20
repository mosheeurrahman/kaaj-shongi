import { useEffect, useRef, useState } from "react";
import { getJson, putJson } from "../services/api.js";
import { useAuth } from "./useAuth.js";

// Keep server lookups local to this signed-in account and brief navigation bursts.
const recentLocations = new WeakMap();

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

function createState(customerId, account) {
  const recent = recentLocations.get(account);
  const restored = recent?.expiresAt > Date.now();
  const location = restored ? recent.location : readSavedLocation(customerId);
  const enabled = Boolean(location) && readFilterPreference(customerId);
  return { scope: { customerId, restored }, location, enabled, status: "idle", error: "" };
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

export function useDiscoveryLocation() {
  const { status: authStatus, account } = useAuth();
  const customerId = authStatus === "authenticated" && account?.role === "customer" ? account.id : null;
  const [state, setState] = useState(() => createState(customerId, account));
  const pending = useRef(null);

  let current = state;
  if (state.scope.customerId !== customerId) {
    current = createState(customerId, account);
    setState(current);
  }
  const { scope, location, enabled, status, error } = current;

  useEffect(() => {
    if (!customerId || location || scope.restored) return;
    const controller = new AbortController();
    getJson("/api/location/me", { authenticated: true, signal: controller.signal })
      .then((saved) => {
        if (controller.signal.aborted || pending.current) return;
        const address = hasCoordinates(saved) ? { ...saved, source: "address" } : null;
        recentLocations.set(account, { location: address, expiresAt: Date.now() + 30_000 });
        if (!address) return;
        setState((previous) => previous.scope === scope && previous.status === "idle" ? {
          ...previous, location: address, enabled: readFilterPreference(customerId),
        } : previous);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setState((previous) => previous.scope === scope && previous.status === "idle"
            ? { ...previous, error: "Could not load your saved location. Select a location below." } : previous);
        }
      });
    return () => controller.abort();
  }, [account, customerId, location, scope]);

  useEffect(() => () => {
    if (pending.current?.scope === scope) {
      pending.current.controller.abort();
      pending.current = null;
    }
  }, [scope]);

  function update(fields) {
    setState((previous) => previous.scope === scope ? { ...previous, ...fields } : previous);
  }

  async function selectLocation(nextStatus, load) {
    if (!customerId || pending.current) return;

    const controller = new AbortController();
    pending.current = { scope, controller };
    update({ status: nextStatus, error: "" });

    try {
      const selected = await load(controller.signal);
      if (controller.signal.aborted) return;
      if (!hasCoordinates(selected)) throw new Error("No valid coordinates were returned. Try again or enter another address.");

      if (selected.source === "address") {
        recentLocations.delete(account);
        try {
          sessionStorage.setItem(storageKey(customerId), JSON.stringify(selected));
        } catch {
          // The selected address is still available for this visit.
        }
      }

      storeFilterPreference(customerId, true);
      update({ location: selected, enabled: true, status: "success" });
    } catch (failure) {
      if (!controller.signal.aborted) {
        update({ status: "error", error: failure.message || "Could not set your location. Please try again." });
      }
    } finally {
      if (pending.current?.controller === controller) pending.current = null;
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
      const saved = await putJson("/api/location/me", { address }, { authenticated: true, signal });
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
    isLocationFilterEnabled: enabled,
    status,
    error,
    useCurrentLocation: () => selectLocation("locating", getDeviceLocation),
    saveAddress,
    setLocationFilterEnabled,
  };
}
