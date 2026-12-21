import { useEffect, useMemo, useState } from "react";
import { searchMarketplace } from "../services/marketplaceService.js";
import { refreshMarketplace } from "../utils/marketplaceRefresh.js";

const loading = { items: [], hasNext: false, status: "loading" };

export function useMarketplacePage(kind, pageSize, offset, { sort, filters, nearbyParams } = {}) {
  const [result, setResult] = useState(null);
  const query = useMemo(() => {
    // One extra row tells us whether another page exists without a count request.
    const params = new URLSearchParams({ limit: pageSize + 1, offset });
    if (sort) params.set("sort", sort);
    for (const [key, value] of Object.entries(filters ?? {})) {
      if (value !== "" && value != null) params.set(key, value);
    }
    for (const [key, value] of new URLSearchParams(nearbyParams)) params.set(key, value);
    return { kind, params, pageSize };
  }, [kind, pageSize, offset, sort, filters, nearbyParams]);

  useEffect(() => {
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

  return result?.query === query ? result : loading;
}
