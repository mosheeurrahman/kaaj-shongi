import { getJson, putJson } from "./api.js";

// Only public category metadata is shared. Keep prices, rankings and bookings live.
let categories;
let expiresAt = 0;

export async function getMarketplaceCategories(signal) {
  if (Date.now() < expiresAt) return categories;
  const data = await getJson("/api/marketplace/categories", { signal });
  categories = Array.isArray(data?.categories) ? data.categories : [];
  expiresAt = Date.now() + 30_000;
  return categories;
}

export function searchMarketplace(kind, params, signal) {
  const path = kind === "services" ? "services/search" : "providers";
  return getJson(`/api/marketplace/${path}?${params}`, { signal });
}

export function getProviderProfile(providerId, signal) {
  return getJson(`/api/marketplace/providers/${encodeURIComponent(providerId)}`, { signal });
}

export function getDiscoveryLocation(signal) {
  return getJson("/api/location/me", { authenticated: true, signal });
}

export function saveDiscoveryLocation(address, signal) {
  return putJson("/api/location/me", { address }, { authenticated: true, signal });
}

export function getServiceDetails(serviceId, signal) {
  return getJson(`/api/services/${serviceId}`, { signal });
}

export function getServicePortfolio(serviceId) {
  return getJson(`/api/services/${serviceId}/portfolio`);
}
