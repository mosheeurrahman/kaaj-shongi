import { useEffect, useMemo, useState } from "react";
import { getMarketplaceCategories, searchMarketplace } from "../services/marketplaceService.js";
import { refreshMarketplace } from "../utils/marketplaceRefresh.js";

export const filterNames = ["keyword", "category_id", "service_name", "min_price", "max_price", "min_rating"];

const loading = { items: [], hasNext: false, status: "loading" };

export function useMarketplaceCategories() {
  const [categories, setCategories] = useState(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    getMarketplaceCategories(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setCategories(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, []);
  return { categories, error };
}

export function useMarketplacePage(kind, pageSize, { page = 1, filters = "", origin, radiusKm, preview = false } = {}) {
  const [result, setResult] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const { latitude, longitude } = origin ?? {};
  const query = useMemo(() => {
    const params = new URLSearchParams(filters);
    // Only paginated results need a lookahead row.
    params.set("limit", preview ? pageSize : pageSize + 1);
    params.set("offset", (page - 1) * pageSize);
    if (latitude != null && longitude != null) {
      params.set("latitude", latitude);
      params.set("longitude", longitude);
      params.set("radius_km", radiusKm);
    }
    return { kind, params, pageSize, attempt };
  }, [kind, pageSize, page, filters, latitude, longitude, radiusKm, preview, attempt]);

  useEffect(() => {
    if (!query.kind) return;
    const controller = new AbortController();
    const { signal } = controller;
    const stop = refreshMarketplace(async () => {
      try {
        const data = await searchMarketplace(query.kind, query.params, signal);
        if (signal.aborted) return;
        const items = Array.isArray(data?.[query.kind]) ? data[query.kind] : [];
        setResult({
          query,
          items: items.slice(0, query.pageSize),
          hasNext: items.length > query.pageSize,
          status: "loaded",
        });
      } catch (error) {
        if (!signal.aborted && error.name !== "AbortError") {
          setResult({ ...loading, query, status: "error" });
        }
      }
    });
    return () => {
      stop();
      controller.abort();
    };
  }, [query]);

  const current = result?.query === query ? result : loading;
  return { ...current, retry: () => setAttempt((previous) => previous + 1) };
}
