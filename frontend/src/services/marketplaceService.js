import { getJson } from "./api.js";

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
