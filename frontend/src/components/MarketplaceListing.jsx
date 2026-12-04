import { useEffect, useState } from "react";
import { apiRequest } from "../services/api.js";

const PAGE_SIZE = 12;
const LOADING_RESULT = { status: "loading", items: [], hasNextPage: false };
const listings = {
  services: { endpoint: "/api/marketplace/services/search", heading: "Find services", pageLabel: "Service results pages" },
  providers: { endpoint: "/api/marketplace/providers", heading: "Find providers", pageLabel: "Provider results pages" },
};

export default function MarketplaceListing({ type, categories, categoryStatus, initialCategory, renderItem }) {
  const { endpoint, heading, pageLabel } = listings[type];
  const [search, setSearch] = useState(() => ({
    filters: initialCategory ? { category_id: initialCategory } : {}, offset: 0,
  }));
  const [category, setCategory] = useState(initialCategory ?? "");
  const [result, setResult] = useState(LOADING_RESULT);
  const [priceError, setPriceError] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function loadResults() {
      // The API returns a page count, so request one extra item to detect the next page.
      const params = new URLSearchParams({
        ...search.filters,
        limit: PAGE_SIZE + 1,
        offset: search.offset,
      });
      try {
        const data = await apiRequest(`${endpoint}?${params}`, {
          signal: controller.signal,
          cache: "no-store",
        });
        const items = data?.[type];
        if (!Array.isArray(items)) {
          throw new Error("Invalid marketplace response");
        }
        if (!controller.signal.aborted) {
          setResult({
            status: "loaded",
            items: items.slice(0, PAGE_SIZE),
            hasNextPage: items.length > PAGE_SIZE,
          });
        }
      } catch {
        if (!controller.signal.aborted) {
          setResult({ status: "error", items: [], hasNextPage: false });
        }
      }
    }

    void loadResults();
    return () => controller.abort();
  }, [endpoint, search, type]);

  function loadPage(filters, offset) {
    setResult(LOADING_RESULT);
    setSearch({ filters, offset });
  }

  function submitSearch(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const minPrice = form.get("min_price");
    const maxPrice = form.get("max_price");
    if (minPrice && maxPrice && Number(minPrice) > Number(maxPrice)) {
      setPriceError("Minimum price must be less than or equal to maximum price.");
      return;
    }

    setPriceError("");
    const filters = {};
    for (const [name, value] of form) {
      const trimmedValue = value.trim();
      if (trimmedValue) filters[name] = trimmedValue;
    }
    loadPage(filters, 0);
  }

  const { status, items, hasNextPage } = result;
  const { filters, offset } = search;
  const headingId = `${type}-title`;

  return (
    <section className="service-listing" aria-labelledby={headingId}>
      <h2 id={headingId}>{heading}</h2>

      <form className="service-filters" onSubmit={submitSearch}>
        <label>
          Keyword
          <input name="keyword" type="search" />
        </label>
        <label>
          Category
          <select name="category_id" value={category} onChange={(event) => setCategory(event.target.value)}
            disabled={categoryStatus !== "loaded"}>
            <option value="">All categories</option>
            {categories.map((category) => (
              <option key={category.id} value={category.id}>{category.name}</option>
            ))}
          </select>
        </label>
        {type === "providers" && (
          <label>
            Service name
            <input name="service_name" type="search" />
          </label>
        )}
        <label>
          Minimum price
          <input name="min_price" type="number" min="0" step="any" />
        </label>
        <label>
          Maximum price
          <input name="max_price" type="number" min="0" step="any" />
        </label>
        <button className="refresh-button service-search-button" type="submit">Search</button>
      </form>

      {categoryStatus === "error" && <p>Category filtering is unavailable right now.</p>}
      {priceError && <p role="alert">{priceError}</p>}
      {status === "loading" && <p role="status">Loading {type}…</p>}
      {status === "error" && (
        <div>
          <p role="alert">Couldn’t load {type}.</p>
          <button className="refresh-button" type="button" onClick={() => loadPage(filters, offset)}>
            Try again
          </button>
        </div>
      )}
      {status === "loaded" && items.length === 0 && <p role="status">No matching {type} found.</p>}
      {status === "loaded" && items.length > 0 && (
        <ul className="service-grid">{items.map(renderItem)}</ul>
      )}

      {(offset > 0 || hasNextPage) && (
        <nav className="service-pagination" aria-label={pageLabel}>
          <button
            className="refresh-button"
            type="button"
            disabled={offset === 0 || status === "loading"}
            onClick={() => loadPage(filters, offset - PAGE_SIZE)}
          >
            Previous
          </button>
          <span aria-live="polite">Page {offset / PAGE_SIZE + 1}</span>
          <button
            className="refresh-button"
            type="button"
            disabled={!hasNextPage}
            onClick={() => loadPage(filters, offset + PAGE_SIZE)}
          >
            Next
          </button>
        </nav>
      )}
    </section>
  );
}
