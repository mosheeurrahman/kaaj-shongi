import { lazy, Suspense, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import DiscoveryLocationControls from "../../components/discovery/DiscoveryLocationControls.jsx";
import MarketplaceCards from "../../components/discovery/MarketplaceCards.jsx";
import { RADIUS_OPTIONS_KM, useDiscoveryLocation } from "../../hooks/useDiscoveryLocation.js";
import { filterNames, useMarketplaceCategories, useMarketplacePage } from "../../hooks/useMarketplacePage.js";
import { assistantPath } from "../../routes/assistantPath.js";
import "./MarketplaceSearchPage.css";

const ProviderDiscoveryMap = lazy(() => import("../../components/discovery/ProviderDiscoveryMap.jsx"));
const PAGE_SIZE = 12;

export default function MarketplaceSearchPage() {
  const [params, setParams] = useSearchParams();
  const { origin, restoring, radiusKm, setRadiusKm } = useDiscoveryLocation();
  const { categories, error } = useMarketplaceCategories();
  const [formError, setFormError] = useState("");
  const [expandFilters] = useState(() => window.matchMedia("(min-width: 761px)").matches);

  const providers = params.get("by") === "providers";
  const kind = providers ? "providers" : "services";
  const map = providers && params.get("view") === "map";
  const pageNumber = Number(params.get("page"));
  const page = Number.isSafeInteger(pageNumber * PAGE_SIZE) && pageNumber > 0 ? pageNumber : 1;
  const radius = Number(params.get("radius_km"));
  const distance = RADIUS_OPTIONS_KM.includes(radius) ? radius : radiusKm;
  const requestedSort = params.get("sort");
  const sort = requestedSort === "lowest_price" || (requestedSort === "nearest" && origin)
    ? requestedSort : "recommended";

  useEffect(() => {
    if (distance !== radiusKm) setRadiusKm(distance);
  }, [distance, radiusKm, setRadiusKm]);

  const criteria = new URLSearchParams();
  for (const name of filterNames) {
    const value = params.get(name)?.trim();
    if (value) criteria.set(name, value);
  }
  const filters = new URLSearchParams(criteria);
  filters.set("sort", sort);
  const result = useMarketplacePage(origin ? kind : null, PAGE_SIZE, {
    page, filters: filters.toString(), origin, radiusKm: distance,
  });

  // -- search: Updates URL search params (resets page to 1 by default)
  function change(values, resetPage = true) {
    const next = new URLSearchParams(params);
    if (resetPage) next.delete("page");
    if (origin) next.set("radius_km", distance);
    for (const [key, value] of Object.entries(values)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    if (next.toString() !== params.toString()) setParams(next);
  }

  function submit(event) {
    event.preventDefault();
    if (!origin) return;
    const form = new FormData(event.currentTarget);
    const values = {};
    for (const name of filterNames) values[name] = form.get(name)?.trim() || "";
    if (values.min_price && values.max_price && Number(values.min_price) > Number(values.max_price)) {
      setFormError("Minimum price cannot exceed maximum price.");
      return;
    }
    setFormError("");
    change(values);
  }

  function reset(event) {
    event.currentTarget.form.reset();
    setFormError("");
    const next = new URLSearchParams();
    if (providers) next.set("by", "providers");
    if (origin) next.set("radius_km", distance);
    setParams(next);
  }

  return (
    <div className="msp-page">
      <header className="msp-heading">
        <h1>Search the marketplace</h1>
        <Link className="msp-link" to={assistantPath}>Ask the AI assistant</Link>
      </header>
      <section className="msp-filter-box" aria-label="Marketplace search">
        <form role="search" key={criteria.toString()} onSubmit={submit}>
          <div className="msp-search-row">
            <label className="msp-field">Search by
              <select value={kind} onChange={(event) => {
                setFormError("");
                change({ by: event.target.value === "providers" ? "providers" : "", view: "", service_name: "" });
              }}>
                <option value="services">By Service</option>
                <option value="providers">By Provider</option>
              </select>
            </label>
            <label className="msp-field">{providers ? "Find a provider" : "Find a service"}
              <input type="search" name="keyword" defaultValue={criteria.get("keyword") || ""}
                placeholder={providers ? "Provider or service name" : "Service, category or provider"} />
            </label>
            <button type="submit" disabled={!origin} className="msp-btn msp-btn--primary">Search</button>
          </div>
          <details className="msp-filters" open={expandFilters}>
            <summary>Advanced filters</summary>
            <div className="msp-filter-form">
              <label className="msp-field">Category
                <select name="category_id" defaultValue={criteria.get("category_id") || ""} key={categories?.length}>
                  <option value="">All categories</option>
                  {categories?.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
                </select>
                {error && <span role="alert">Categories unavailable</span>}
              </label>
              {(providers || criteria.has("service_name")) && (
                <label className="msp-field">Service name
                  <input name="service_name" type="search" defaultValue={criteria.get("service_name") || ""} />
                </label>
              )}
              <label className="msp-field">Minimum price (৳)
                <input name="min_price" type="number" min="0" step="any" defaultValue={criteria.get("min_price") || ""} />
              </label>
              {/* -- search: Maximum price filter input (name="max_price") */}
              <label className="msp-field">Maximum price (৳)
                <input name="max_price" type="number" min="0" step="any" defaultValue={criteria.get("max_price") || ""} />
              </label>
              <label className="msp-field">Minimum rating
                <select name="min_rating" defaultValue={criteria.get("min_rating") || ""}>
                  <option value="">Any rating</option>
                  {[4.5, 4, 3, 2, 1].map((value) => <option key={value} value={value}>{value}+ stars</option>)}
                </select>
              </label>
              {/* -- search button: Filter action buttons */}
              <button type="button" className="msp-btn msp-btn--outline" onClick={reset}>Reset filters</button>
            </div>
          </details>
          {formError && <p className="msp-error" role="alert">{formError}</p>}
        </form>
        <DiscoveryLocationControls radiusKm={distance} onRadiusChange={(value) => change({ radius_km: value })}
          onLocationChange={() => change({ radius_km: distance })} />
      </section>

      {!origin ? <p role="status">{restoring ? "Checking location…" : "Confirm your location to see results."}</p> : <>
        <div className="msp-heading">
          <h2>{providers ? "Providers" : "Services"}</h2>
          {providers && (
            <div className="msp-switch" role="group" aria-label="Provider display">
              <button type="button" aria-pressed={!map} onClick={() => change({ view: "" }, false)}>Results</button>
              <button type="button" aria-pressed={map} onClick={() => change({ view: "map" }, false)}>Map</button>
            </div>
          )}
          <label className="msp-field">Sort by
            <select value={sort} onChange={(event) => change({ sort: event.target.value })}>
              <option value="recommended">Recommended</option>
              <option value="nearest" disabled={!origin}>Nearest provider</option>
              <option value="lowest_price">Lowest price</option>
            </select>
          </label>
        </div>
        {result.status === "loaded" && result.items.length > 0 && (
          <p className="msp-status" role="status">
            Page {page} · {result.items.length} {result.items.length === 1 ? kind.slice(0, -1) : kind} on this page
            {map && ". The map shows only providers on this page with a known location."}
          </p>
        )}
        <MarketplaceCards kind={kind} result={result}
          empty={origin ? `No matching ${kind} within ${distance} km.` : undefined}>
          {map ? (
            <Suspense fallback={<p role="status">Loading provider map…</p>}>
              <ProviderDiscoveryMap providers={result.items} />
            </Suspense>
          ) : null}
        </MarketplaceCards>
        {(page > 1 || result.hasNext) && (
          <nav className="msp-pager" aria-label="Search results pages">
            <button type="button" className="msp-btn msp-btn--outline" disabled={page === 1}
              onClick={() => change({ page: page - 1 }, false)}>Previous</button>
            <span>Page {page}</span>
            <button type="button" className="msp-btn msp-btn--outline" disabled={!result.hasNext}
              onClick={() => change({ page: page + 1 }, false)}>Next</button>
          </nav>
        )}
      </>}
    </div>
  );
}
