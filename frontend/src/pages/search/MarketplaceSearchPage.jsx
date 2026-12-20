/* Feature 1.4: Service Search & Discovery — Member 4 (Fuad) */

import { formatBookingAmount } from "../../utils/bookingFormatting.js";
import { refreshMarketplace } from "../../utils/marketplaceRefresh.js";
import VerifiedBadge from "../../components/VerifiedBadge.jsx";
import { lazy, Suspense, useEffect, useId, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import DiscoveryLocationControls from "../../components/discovery/DiscoveryLocationControls.jsx";
import { useAuth } from "../../hooks/useAuth.js";
import { useDiscoveryLocation } from "../../hooks/useDiscoveryLocation.js";
import { getMarketplaceCategories } from "../../services/marketplaceService.js";
import { getJson } from "../../services/api.js";
import "./MarketplaceSearchPage.css";
import "../../components/discovery/ProviderDiscovery.css";

const ProviderDiscoveryMap = lazy(() => import("../../components/discovery/ProviderDiscoveryMap.jsx"));
const PAGE_SIZE = 12;
const DEFAULT_RADIUS_KM = 10;

export default function MarketplaceSearchPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { account } = useAuth();
  const discoveryLocation = useDiscoveryLocation();

  const keywordId = useId();
  const categoryId = useId();
  const serviceNameId = useId();
  const minPriceId = useId();
  const maxPriceId = useId();

  const [tab, setTab] = useState("services");
  const [categories, setCategories] = useState([]);
  const [categoryError, setCategoryError] = useState(false);
  const [radiusKm, setRadiusKm] = useState(DEFAULT_RADIUS_KM);

  const [keyword, setKeyword] = useState(() => searchParams.get("keyword") || "");
  const [selectedCategory, setSelectedCategory] = useState(() => searchParams.get("category_id") || "");
  const [serviceName, setServiceName] = useState(() => searchParams.get("service_name") || "");
  const [minPrice, setMinPrice] = useState(() => searchParams.get("min_price") || "");
  const [maxPrice, setMaxPrice] = useState(() => searchParams.get("max_price") || "");

  const [appliedFilters, setAppliedFilters] = useState(() => ({
    keyword: searchParams.get("keyword") || "",
    category_id: searchParams.get("category_id") || "",
    service_name: searchParams.get("service_name") || "",
    min_price: searchParams.get("min_price") || "",
    max_price: searchParams.get("max_price") || "",
  }));

  const [sort, setSort] = useState("recommended");
  const [offset, setOffset] = useState(0);
  const [items, setItems] = useState([]);
  const [hasNext, setHasNext] = useState(false);
  const [status, setStatus] = useState("loading");
  const [priceError, setPriceError] = useState("");

  const showProviderDiscovery = account?.role === "customer";
  const nearbyLocation = showProviderDiscovery && discoveryLocation.isLocationFilterEnabled
    ? discoveryLocation.location
    : null;
  const nearbyParams = nearbyLocation ? new URLSearchParams({
    latitude: String(nearbyLocation.latitude),
    longitude: String(nearbyLocation.longitude),
    radius_km: String(radiusKm),
  }).toString() : "";
  const [previousNearbyParams, setPreviousNearbyParams] = useState(nearbyParams);

  if (nearbyParams !== previousNearbyParams) {
    // Reset pagination before the effect requests results for the new nearby search.
    setPreviousNearbyParams(nearbyParams);
    if (!nearbyParams && sort === "nearest") setSort("recommended");
    setOffset(0);
    setHasNext(false);
    setStatus("loading");
  }

  useEffect(() => {
    const controller = new AbortController();
    getMarketplaceCategories(controller.signal)
      .then(setCategories)
      .catch(() => {
        if (!controller.signal.aborted) setCategoryError(true);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const endpoint =
      tab === "services" ? "/api/marketplace/services/search" : "/api/marketplace/providers";

    const params = new URLSearchParams({
      sort,
      limit: String(PAGE_SIZE + 1),
      offset: String(offset),
    });

    Object.entries(appliedFilters).forEach(([key, val]) => {
      if (val !== "" && val != null) params.set(key, String(val));
    });
    new URLSearchParams(nearbyParams).forEach((value, key) => params.set(key, value));

    async function loadResults(refreshing = false) {
      if (!refreshing) setStatus("loading");
      try {
        const data = await getJson(`${endpoint}?${params}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        const list = Array.isArray(data?.[tab]) ? data[tab] : [];
        setItems(list.slice(0, PAGE_SIZE));
        setHasNext(list.length > PAGE_SIZE);
        setStatus("loaded");
      } catch (err) {
        if (!controller.signal.aborted && err.name !== "AbortError") setStatus("error");
      }
    }

    const stop = refreshMarketplace(loadResults);
    return () => {
      stop();
      controller.abort();
    };
  }, [tab, appliedFilters, offset, nearbyParams, sort]);

  function handleSubmit(e) {
    e.preventDefault();
    if (minPrice !== "" && maxPrice !== "" && Number(minPrice) > Number(maxPrice)) {
      setPriceError("Minimum price must be less than or equal to maximum price.");
      return;
    }

    setPriceError("");
    const next = {
      keyword: keyword.trim(),
      category_id: selectedCategory,
      service_name: serviceName.trim(),
      min_price: minPrice.trim(),
      max_price: maxPrice.trim(),
    };
    if (status === "loaded" && !offset && Object.keys(next).every((key) => next[key] === appliedFilters[key])) return;
    setAppliedFilters(next);
    setOffset(0);

    const urlParams = new URLSearchParams();
    Object.entries(next).forEach(([k, v]) => {
      if (v) urlParams.set(k, v);
    });
    setSearchParams(urlParams, { replace: true });
  }

  function handleReset() {
    setSort("recommended");
    setKeyword("");
    setSelectedCategory("");
    setServiceName("");
    setMinPrice("");
    setMaxPrice("");
    setPriceError("");
    const empty = { keyword: "", category_id: "", service_name: "", min_price: "", max_price: "" };
    setAppliedFilters(empty);
    setOffset(0);
    setSearchParams({}, { replace: true });
  }

  function switchTab(nextTab) {
    if (nextTab !== tab) {
      setHasNext(false);
      setStatus("loading");
    }
    setTab(nextTab);
    setOffset(0);
  }

  return (
    <div className="msp-page">
      <header className="msp-header">
        <h1>Search the marketplace</h1>
        <p>Find a specific service or filter providers by category, service name, and price range.</p>
      </header>

      <div className="msp-tabs" role="tablist" aria-label="Search target">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "services"}
          className={`msp-tab ${tab === "services" ? "is-active" : ""}`}
          onClick={() => switchTab("services")}
        >
          Services
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "providers"}
          className={`msp-tab ${tab === "providers" ? "is-active" : ""}`}
          onClick={() => switchTab("providers")}
        >
          Providers
        </button>
      </div>

      <section className="msp-filter-box">
        <search>
          <form className="msp-filter-form" onSubmit={handleSubmit}>
            <div className="msp-field">
              <label htmlFor={keywordId}>Keyword</label>
              <input
                id={keywordId}
                type="search"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                placeholder="e.g. AC, Plumbing, Karim..."
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
              />
            </div>

            <div className="msp-field">
              <label htmlFor={categoryId}>Category</label>
              <select
                id={categoryId}
                value={selectedCategory}
                onChange={(e) => setSelectedCategory(e.target.value)}
              >
                <option value="">All categories</option>
                {categories.map((cat) => (
                  <option key={cat.id} value={cat.id}>
                    {cat.name}
                  </option>
                ))}
              </select>
              {categoryError && <span role="alert" className="msp-error">Categories unavailable</span>}
            </div>

            {tab === "providers" && (
              <div className="msp-field">
                <label htmlFor={serviceNameId}>Service name</label>
                <input
                  id={serviceNameId}
                  type="search"
                  value={serviceName}
                  onChange={(e) => setServiceName(e.target.value)}
                  placeholder="e.g. Pipe repair"
                />
              </div>
            )}

            <div className="msp-field">
              <label htmlFor={minPriceId}>Minimum price (৳)</label>
              <input
                id={minPriceId}
                type="number"
                min="0"
                step="any"
                value={minPrice}
                onChange={(e) => setMinPrice(e.target.value)}
                placeholder="0"
              />
            </div>

            <div className="msp-field">
              <label htmlFor={maxPriceId}>Maximum price (৳)</label>
              <input
                id={maxPriceId}
                type="number"
                min="0"
                step="any"
                value={maxPrice}
                onChange={(e) => setMaxPrice(e.target.value)}
                placeholder="5000"
              />
            </div>

            <label className="msp-field">
              Sort by
              <select value={sort} onChange={(event) => { setSort(event.target.value); setOffset(0); }}>
                <option value="recommended">Recommended</option>
                <option value="nearest" disabled={!nearbyLocation}>Nearest provider</option>
                <option value="lowest_price">Lowest price</option>
              </select>
            </label>
            <div className="msp-filter-actions">
              <button type="submit" className="msp-btn msp-btn--primary">
                Search
              </button>
              <button type="button" className="msp-btn msp-btn--outline" onClick={handleReset}>
                Reset
              </button>
            </div>
          </form>
        </search>

        {priceError && (
          <p className="msp-error" role="alert">
            {priceError}
          </p>
        )}
      </section>

      {showProviderDiscovery && (
        <DiscoveryLocationControls
          key={account.id}
          discoveryLocation={discoveryLocation}
          radiusKm={radiusKm}
          onRadiusChange={setRadiusKm}
        />
      )}

      {status === "loading" && (
        <p className="msp-status" role="status">
          Loading {tab}...
        </p>
      )}
      {status === "error" && (
        <p className="msp-error" role="alert">
          Could not load {tab}. Please try again.
        </p>
      )}
      {status === "loaded" && items.length === 0 && (
        <p className="msp-status" role="status">
          {nearbyLocation ? `No matching ${tab} found within ${radiusKm} km.` : `No matching ${tab} found.`}
        </p>
      )}

      {status === "loaded" && items.length > 0 && tab === "services" && (
        <ul className="msp-grid">
          {items.map((svc) => (
            <li key={svc.service_id} className="msp-card">
              <span className="msp-badge">{svc.category_name}</span>
              <h3>{svc.service_name}</h3>
              <p className="msp-desc">{svc.description || "Professional local service."}</p>
              <div className="msp-price">Price {formatBookingAmount(svc.price)}</div>
              <div className="msp-provider-row">
                <span>Provider: </span>
                <Link to={`/customer/providers/${encodeURIComponent(svc.provider_id)}`} className="msp-link">
                  {svc.provider_name}{svc.is_verified && <VerifiedBadge />}
                </Link>
              </div>
              {nearbyLocation && Number.isFinite(svc.distance_km) && <span>{svc.distance_km} km away</span>}
              {svc.provider_address && <div className="msp-muted">{svc.provider_address}</div>}
              <Link
                to={`/customer/services/${encodeURIComponent(svc.service_id)}`}
                className="msp-btn msp-btn--outline msp-card-action"
              >
                View details
              </Link>
            </li>
          ))}
        </ul>
      )}

      {status === "loaded" && items.length > 0 && tab === "providers" && showProviderDiscovery && (
        <Suspense fallback={<p role="status">Loading provider map…</p>}>
          <ProviderDiscoveryMap providers={items} />
        </Suspense>
      )}

      {status === "loaded" && items.length > 0 && tab === "providers" && (
        <ul className="msp-grid">
          {items.map((prov) => (
            <li key={prov.id} className="msp-card">
              <h3>
                <Link to={`/customer/providers/${encodeURIComponent(prov.id)}`} className="msp-link">
                  {prov.name}{prov.is_verified && <VerifiedBadge />}
                </Link>
              </h3>
              <p className="msp-desc">{prov.bio || "Experienced local service professional."}</p>
              <div className="msp-muted">{prov.address || "Address unavailable"}</div>
              <div className="msp-prov-stats">
                {prov.average_rating > 0 && <span>★ {prov.average_rating.toFixed(2)}</span>}
                <span>Services: <strong>{prov.service_count}</strong></span>
                {nearbyLocation && Number.isFinite(prov.distance_km) && (
                  <span><strong>{prov.distance_km} km away</strong></span>
                )}
                {prov.min_price != null && (
                  <span>
                    Price: <strong>{formatBookingAmount(prov.min_price)}</strong>
                    {prov.max_price !== prov.min_price ? ` – ${formatBookingAmount(prov.max_price)}` : ""}
                  </span>
                )}
              </div>
              <Link
                to={`/customer/providers/${encodeURIComponent(prov.id)}`}
                className="msp-btn msp-btn--primary msp-card-action"
              >
                View profile
              </Link>
            </li>
          ))}
        </ul>
      )}

      {(offset > 0 || hasNext) && (
        <nav className="msp-pager" aria-label="Search results pages">
          <button
            type="button"
            className="msp-btn msp-btn--outline"
            disabled={offset === 0 || status === "loading"}
            onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
          >
            Previous
          </button>
          <span aria-live="polite">Page {offset / PAGE_SIZE + 1}</span>
          <button
            type="button"
            className="msp-btn msp-btn--outline"
            disabled={!hasNext || status !== "loaded"}
            onClick={() => setOffset((o) => o + PAGE_SIZE)}
          >
            Next
          </button>
        </nav>
      )}
    </div>
  );
}
