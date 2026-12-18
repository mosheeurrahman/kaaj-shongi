import { getBlob, getJson } from "./api.js";

const earningsApi = "/api/provider/earnings";

function reportPath(path, { startDate, endDate, categoryId } = {}, options = {}) {
  const query = new URLSearchParams(options);
  if (startDate) query.set("start_date", startDate);
  if (endDate) query.set("end_date", endDate);
  if (categoryId) query.set("category_id", categoryId);
  return query.size ? `${earningsApi}${path}?${query}` : `${earningsApi}${path}`;
}

export function getEarningsSummary(filters, signal) {
  return getJson(reportPath("/summary", filters), { authenticated: true, signal });
}

export function getEarningsSeries(filters, period, signal) {
  return getJson(reportPath("/series", filters, { period }), { authenticated: true, signal });
}

export function getEarningsCategories(filters, limit, signal) {
  return getJson(reportPath("/categories", filters, { limit }), { authenticated: true, signal });
}

export function listEarningsHistory(filters, page, signal) {
  return getJson(reportPath("/history", filters, { page, limit: 20 }), { authenticated: true, signal });
}

export function getEarningJob(bookingId, signal) {
  return getJson(`${earningsApi}/jobs/${encodeURIComponent(bookingId)}`, { authenticated: true, signal });
}

export async function listEarningsFilterCategories(signal) {
  const [marketplace, history] = await Promise.all([
    getJson("/api/marketplace/categories", { signal }),
    getEarningsCategories({}, 100, signal),
  ]);
  const names = new Map(history.items.map((item) => [item.category_id, item.category_name]));
  for (const category of marketplace.categories) names.set(category.id, category.name);
  return Array.from(names, ([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name));
}

export function exportEarningsCsv(filters, signal) {
  return getBlob(reportPath("/export", filters), { authenticated: true, signal });
}
