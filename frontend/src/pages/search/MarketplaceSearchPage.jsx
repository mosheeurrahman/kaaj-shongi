/* Feature 1.4: Service Search & Discovery — Member 4 (Fuad) */

import { useEffect, useId, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import DiscoveryLocationControls from "../../components/discovery/DiscoveryLocationControls.jsx";
import ProviderDiscoveryMap from "../../components/discovery/ProviderDiscoveryMap.jsx";
import { useAuth } from "../../hooks/useAuth.js";
import { useDiscoveryLocation } from "../../hooks/useDiscoveryLocation.js";
import { getJson } from "../../services/api.js";
import "./MarketplaceSearchPage.css";
import "../../components/discovery/ProviderDiscovery.css";

const PAGE_SIZE = 12;
const DEFAULT_RADIUS_KM = 10;

function formatPrice(value) {
  const num = Number(value);
  return Number.isFinite(num) ? `৳${num.toFixed(0)}` : "N/A";
}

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

  const [offset, setOffset] = useState(0);
  const [items, setItems] = useState([]);
  const [hasNext, setHasNext] = useState(false);
  const [status, setStatus] = useState("loading");
  const [priceError, setPriceError] = useState("");

  const showProviderDiscovery = tab === "providers" && account?.role === "customer";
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
    setOffset(0);
    setHasNext(false);
    setStatus("loading");
  }

  useEffect(() => {
    const controller = new AbortController();
    getJson("/api/marketplace/categories", { signal: controller.signal })
      .then((data) => setCategories(Array.isArray(data?.categories) ? data.categories : []))
      .catch(() => {});
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const endpoint =
      tab === "services" ? "/api/marketplace/services/search" : "/api/marketplace/providers";

    const params = new URLSearchParams({
      limit: String(PAGE_SIZE + 1),
      offset: String(offset),
    });

    Object.entries(appliedFilters).forEach(([key, val]) => {
      if (val !== "" && val != null) params.set(key, String(val));
    });
    new URLSearchParams(nearbyParams).forEach((value, key) => params.set(key, value));

    async function loadResults() {
      setStatus("loading");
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

    loadResults();
    return () => controller.abort();
  }, [tab, appliedFilters, offset, nearbyParams]);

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
    setAppliedFilters(next);
    setOffset(0);

    const urlParams = new URLSearchParams();
    Object.entries(next).forEach(([k, v]) => {
      if (v) urlParams.set(k, v);
    });
    setSearchParams(urlParams, { replace: true });
  }

  function handleReset() {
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
          {nearbyLocation ? `No matching providers found within ${radiusKm} km.` : `No matching ${tab} found.`}
        </p>
      )}

      {status === "loaded" && items.length > 0 && tab === "services" && (
        <ul className="msp-grid">
          {items.map((svc) => (
            <li key={svc.service_id} className="msp-card">
              <span className="msp-badge">{svc.category_name}</span>
              <h3>{svc.service_name}</h3>
              <p className="msp-desc">{svc.description || "Professional local service."}</p>
              <div className="msp-price">Price {formatPrice(svc.price)}</div>
              <div className="msp-provider-row">
                <span>Provider: </span>
                <Link to={`/providers/${encodeURIComponent(svc.provider_id)}`} className="msp-link">
                  {svc.provider_name}
                </Link>
              </div>
              {svc.provider_address && <div className="msp-muted">{svc.provider_address}</div>}
              <Link
                to={`/services/${encodeURIComponent(svc.service_id)}`}
                className="msp-btn msp-btn--outline msp-card-action"
              >
                View details
              </Link>
            </li>
          ))}
        </ul>
      )}

      {status === "loaded" && items.length > 0 && showProviderDiscovery && (
        <ProviderDiscoveryMap providers={items} />
      )}

      {status === "loaded" && items.length > 0 && tab === "providers" && (
        <ul className="msp-grid">
          {items.map((prov) => (
            <li key={prov.id} className="msp-card">
              <h3>
                <Link to={`/providers/${encodeURIComponent(prov.id)}`} className="msp-link">
                  {prov.name}
                </Link>
              </h3>
              <p className="msp-desc">{prov.bio || "Experienced local service professional."}</p>
              <div className="msp-muted">{prov.address || "Dhaka, Bangladesh"}</div>
              <div className="msp-prov-stats">
                <span>Services: <strong>{prov.service_count}</strong></span>
                {nearbyLocation && Number.isFinite(prov.distance_km) && (
                  <span><strong>{prov.distance_km} km away</strong></span>
                )}
                {prov.min_price != null && (
                  <span>
                    Price: <strong>{formatPrice(prov.min_price)}</strong>
                    {prov.max_price !== prov.min_price ? ` – ${formatPrice(prov.max_price)}` : ""}
                  </span>
                )}
              </div>
              <Link
                to={`/providers/${encodeURIComponent(prov.id)}`}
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
