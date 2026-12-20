/* Feature 1.4: Service Search & Discovery — Member 4 (Fuad) */

import { formatBookingAmount } from "../../utils/bookingFormatting.js";
import { refreshMarketplace } from "../../utils/marketplaceRefresh.js";
import VerifiedBadge from "../../components/VerifiedBadge.jsx";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getMarketplaceCategories } from "../../services/marketplaceService.js";
import { getJson } from "../../services/api.js";
import DiscoveryLocationControls from "../../components/discovery/DiscoveryLocationControls.jsx";
import { useDiscoveryLocation } from "../../hooks/useDiscoveryLocation.js";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import "../search/MarketplaceSearchPage.css";
import "../../components/discovery/ProviderDiscovery.css";
import "./CustomerHomePage.css";

const PAGE_SIZE = 5;

function ProviderCards({ providers }) {
  return (
    <ul className="chp-grid">
      {providers.map((prov) => (
        <li key={prov.id}>
          <Link
            to={`/customer/providers/${encodeURIComponent(prov.id)}`}
            className="chp-card chp-card--link"
          >
            <strong className="chp-card__title">{prov.name}{prov.is_verified && <VerifiedBadge />}</strong>
            <span className="chp-card__desc">{prov.address || "Address unavailable"}</span>
            {Number.isFinite(prov.distance_km) && <span>{prov.distance_km} km away</span>}
            {prov.average_rating > 0 && <span>★ {prov.average_rating.toFixed(2)}</span>}
            <span className="chp-badge">
              {prov.service_count} {prov.service_count === 1 ? "service" : "services"}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function NearbyRecommendations() {
  const discovery = useDiscoveryLocation();
  const [radiusKm, setRadiusKm] = useState(10);
  const location = discovery.isLocationFilterEnabled ? discovery.location : null;
  const load = useCallback((signal) => {
    const params = new URLSearchParams({
      latitude: location.latitude, longitude: location.longitude, radius_km: radiusKm, limit: PAGE_SIZE,
    });
    return getJson(`/api/marketplace/providers?${params}`, { signal });
  }, [location, radiusKm]);
  const { data, isLoading, error, retry } = useBookingRequest(location ? load : null, { refreshIntervalMs: 60000 });

  return (
    <section className="chp-section" aria-labelledby="nearby-heading">
      <div className="chp-section__head"><h2 id="nearby-heading">Top five providers near you</h2></div>
      <DiscoveryLocationControls discoveryLocation={discovery} radiusKm={radiusKm} onRadiusChange={setRadiusKm} />
      {!location && <p className="chp-status">Select a location and enable distance filtering for recommendations.</p>}
      {isLoading && <p role="status">Finding nearby providers…</p>}
      {error && <p className="chp-error" role="alert">Could not load recommendations. <button type="button"
        className="chp-btn chp-btn--outline" onClick={retry}>Retry</button></p>}
      {data?.providers.length === 0 && <p role="status">No providers found within {radiusKm} km.</p>}
      {data?.providers.length > 0 && <ProviderCards providers={data.providers} />}
    </section>
  );
}

export default function CustomerHomePage() {
  const navigate = useNavigate();

  const [keyword, setKeyword] = useState("");
  const [categories, setCategories] = useState([]);
  const [categoryPage, setCategoryPage] = useState(0);
  const [categoryStatus, setCategoryStatus] = useState("loading");

  const [services, setServices] = useState([]);
  const [servicePage, setServicePage] = useState(0);
  const [serviceHasNext, setServiceHasNext] = useState(false);
  const [serviceStatus, setServiceStatus] = useState("loading");

  const [providers, setProviders] = useState([]);
  const [providerPage, setProviderPage] = useState(0);
  const [providerHasNext, setProviderHasNext] = useState(false);
  const [providerStatus, setProviderStatus] = useState("loading");

  useEffect(() => {
    const controller = new AbortController();

    async function loadCategories() {
      setCategoryStatus("loading");
      try {
        const data = await getMarketplaceCategories(controller.signal);
        setCategories(data);
        setCategoryStatus("loaded");
      } catch (err) {
        if (err.name !== "AbortError") setCategoryStatus("error");
      }
    }

    loadCategories();
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({
      limit: String(PAGE_SIZE + 1),
      offset: String(servicePage * PAGE_SIZE),
    });

    async function loadServices(refreshing = false) {
      if (!refreshing) setServiceStatus("loading");
      try {
        const data = await getJson(`/api/marketplace/services/search?${params}`, {
          signal: controller.signal,
        });
        const list = Array.isArray(data?.services) ? data.services : [];
        setServices(list.slice(0, PAGE_SIZE));
        setServiceHasNext(list.length > PAGE_SIZE);
        setServiceStatus("loaded");
      } catch (err) {
        if (err.name !== "AbortError") setServiceStatus("error");
      }
    }

    const stop = refreshMarketplace(loadServices);
    return () => {
      stop();
      controller.abort();
    };
  }, [servicePage]);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({
      limit: String(PAGE_SIZE + 1),
      offset: String(providerPage * PAGE_SIZE),
    });

    async function loadProviders(refreshing = false) {
      if (!refreshing) setProviderStatus("loading");
      try {
        const data = await getJson(`/api/marketplace/providers?${params}`, {
          signal: controller.signal,
        });
        const list = Array.isArray(data?.providers) ? data.providers : [];
        setProviders(list.slice(0, PAGE_SIZE));
        setProviderHasNext(list.length > PAGE_SIZE);
        setProviderStatus("loaded");
      } catch (err) {
        if (err.name !== "AbortError") setProviderStatus("error");
      }
    }

    const stop = refreshMarketplace(loadProviders);
    return () => {
      stop();
      controller.abort();
    };
  }, [providerPage]);

  function handleQuickSearch(e) {
    e.preventDefault();
    const trimmed = keyword.trim();
    navigate(trimmed ? `/customer/search?keyword=${encodeURIComponent(trimmed)}` : "/customer/search");
  }

  const categoryOffset = categoryPage * PAGE_SIZE;
  const visibleCategories = categories.slice(categoryOffset, categoryOffset + PAGE_SIZE);
  const categoryHasNext = categories.length > categoryOffset + PAGE_SIZE;

  return (
    <div className="customer-home-page">
      <section className="chp-hero" aria-labelledby="chp-hero-title">
        <div className="chp-hero__content">
          <h1 id="chp-hero-title">Find the right help.</h1>
          <p className="chp-hero__subtitle">
            Browse local service categories, compare providers, and book trusted professionals.
          </p>
          <search>
            <form className="chp-hero__search" onSubmit={handleQuickSearch}>
              <label htmlFor="home-quick-search" className="chp-sr-only">
                Search services or providers
              </label>
              <input
                id="home-quick-search"
                type="search"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                placeholder="Search AC repair, plumbing, electrician..."
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
              />
              <button type="submit" className="chp-btn chp-btn--primary">
                Search marketplace
              </button>
            </form>
          </search>
        </div>
      </section>

      <section className="chp-section" aria-labelledby="chp-categories-title">
        <div className="chp-section__head">
          <h2 id="chp-categories-title">Service categories</h2>
          <div className="chp-pager">
            <button
              type="button"
              className="chp-btn chp-btn--outline"
              disabled={categoryPage === 0 || categoryStatus !== "loaded"}
              onClick={() => setCategoryPage((p) => p - 1)}
            >
              Previous
            </button>
            <span>Page {categoryPage + 1}</span>
            <button
              type="button"
              className="chp-btn chp-btn--outline"
              disabled={!categoryHasNext || categoryStatus !== "loaded"}
              onClick={() => setCategoryPage((p) => p + 1)}
            >
              Next
            </button>
          </div>
        </div>

        {categoryStatus === "loading" && <p className="chp-status" role="status">Loading categories...</p>}
        {categoryStatus === "error" && <p className="chp-error" role="alert">Could not load categories.</p>}
        {categoryStatus === "loaded" && (
          <ul className="chp-grid">
            {visibleCategories.map((cat) => (
              <li key={cat.id}>
                <Link
                  to={`/customer/search?category_id=${encodeURIComponent(cat.id)}`}
                  className="chp-card chp-card--link"
                >
                  <strong className="chp-card__title">{cat.name}</strong>
                  <span className="chp-card__desc">
                    {cat.description || "Browse available services"}
                  </span>
                  <span className="chp-badge">{cat.service_count} services</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <NearbyRecommendations />

      <section className="chp-section" aria-labelledby="chp-services-title">
        <div className="chp-section__head">
          <h2 id="chp-services-title">Browse services</h2>
          <div className="chp-pager">
            <button
              type="button"
              className="chp-btn chp-btn--outline"
              disabled={servicePage === 0 || serviceStatus !== "loaded"}
              onClick={() => setServicePage((p) => p - 1)}
            >
              Previous
            </button>
            <span>Page {servicePage + 1}</span>
            <button
              type="button"
              className="chp-btn chp-btn--outline"
              disabled={!serviceHasNext || serviceStatus !== "loaded"}
              onClick={() => setServicePage((p) => p + 1)}
            >
              Next
            </button>
          </div>
        </div>

        {serviceStatus === "loading" && <p className="chp-status" role="status">Loading services...</p>}
        {serviceStatus === "error" && <p className="chp-error" role="alert">Could not load services.</p>}
        {serviceStatus === "loaded" && (
          <ul className="chp-grid">
            {services.map((svc) => (
              <li key={svc.service_id}>
                <div className="chp-card">
                  <Link to={`/customer/services/${encodeURIComponent(svc.service_id)}`} className="chp-card__main">
                    <span className="chp-badge">{svc.category_name}</span>
                    <strong className="chp-card__title">{svc.service_name}</strong>
                    <span className="chp-card__price">{formatBookingAmount(svc.price)}</span>
                  </Link>
                  <div className="chp-card__footer">
                    <Link
                      to={`/customer/providers/${encodeURIComponent(svc.provider_id)}`}
                      className="chp-provider-link"
                    >
                      {svc.provider_name}{svc.is_verified && <VerifiedBadge />}
                    </Link>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="chp-section" aria-labelledby="chp-providers-title">
        <div className="chp-section__head">
          <h2 id="chp-providers-title">Browse providers</h2>
          <div className="chp-pager">
            <button
              type="button"
              className="chp-btn chp-btn--outline"
              disabled={providerPage === 0 || providerStatus !== "loaded"}
              onClick={() => setProviderPage((p) => p - 1)}
            >
              Previous
            </button>
            <span>Page {providerPage + 1}</span>
            <button
              type="button"
              className="chp-btn chp-btn--outline"
              disabled={!providerHasNext || providerStatus !== "loaded"}
              onClick={() => setProviderPage((p) => p + 1)}
            >
              Next
            </button>
          </div>
        </div>

        {providerStatus === "loading" && <p className="chp-status" role="status">Loading providers...</p>}
        {providerStatus === "error" && <p className="chp-error" role="alert">Could not load providers.</p>}
        {providerStatus === "loaded" && (
          <ProviderCards providers={providers} />
        )}
      </section>
    </div>
  );
}
