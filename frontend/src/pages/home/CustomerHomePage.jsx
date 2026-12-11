/* Feature 1.4: Service Search & Discovery — Member 4 (Fuad) */

import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getJson } from "../../services/api.js";
import "./CustomerHomePage.css";

const PAGE_SIZE = 5;

function formatPrice(value) {
  const num = Number(value);
  return Number.isFinite(num) ? `৳${num.toFixed(0)}` : "N/A";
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
        const data = await getJson("/api/marketplace/categories", { signal: controller.signal });
        setCategories(Array.isArray(data?.categories) ? data.categories : []);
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

    async function loadServices() {
      setServiceStatus("loading");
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

    loadServices();
    return () => controller.abort();
  }, [servicePage]);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({
      limit: String(PAGE_SIZE + 1),
      offset: String(providerPage * PAGE_SIZE),
    });

    async function loadProviders() {
      setProviderStatus("loading");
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

    loadProviders();
    return () => controller.abort();
  }, [providerPage]);

  function handleQuickSearch(e) {
    e.preventDefault();
    const trimmed = keyword.trim();
    navigate(trimmed ? `/search?keyword=${encodeURIComponent(trimmed)}` : "/search");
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
                  to={`/search?category_id=${encodeURIComponent(cat.id)}`}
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
                  <Link to={`/services/${encodeURIComponent(svc.service_id)}`} className="chp-card__main">
                    <span className="chp-badge">{svc.category_name}</span>
                    <strong className="chp-card__title">{svc.service_name}</strong>
                    <span className="chp-card__price">{formatPrice(svc.price)}</span>
                  </Link>
                  <div className="chp-card__footer">
                    <Link
                      to={`/providers/${encodeURIComponent(svc.provider_id)}`}
                      className="chp-provider-link"
                    >
                      {svc.provider_name}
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
          <ul className="chp-grid">
            {providers.map((prov) => (
              <li key={prov.id}>
                <Link
                  to={`/providers/${encodeURIComponent(prov.id)}`}
                  className="chp-card chp-card--link"
                >
                  <strong className="chp-card__title">{prov.name}</strong>
                  <span className="chp-card__desc">{prov.address || "Dhaka, Bangladesh"}</span>
                  <span className="chp-badge">
                    {prov.service_count} {prov.service_count === 1 ? "service" : "services"}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
