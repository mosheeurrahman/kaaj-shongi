import { useLayoutEffect, useRef, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import DiscoveryLocationControls from "../../components/discovery/DiscoveryLocationControls.jsx";
import MarketplaceCards from "../../components/discovery/MarketplaceCards.jsx";
import { useAuth } from "../../hooks/useAuth.js";
import { useDiscoveryLocation } from "../../hooks/useDiscoveryLocation.js";
import { filterNames, useMarketplaceCategories, useMarketplacePage } from "../../hooks/useMarketplacePage.js";
import { assistantPath } from "../../routes/assistantPath.js";
import "./CustomerHomePage.css";

export default function CustomerHomePage() {
  const [params] = useSearchParams();
  // Older bookmarks opened marketplace results directly on Home.
  if ([...filterNames, "by", "sort", "page", "view"].some((key) => params.has(key))) {
    return <Navigate replace to={{ pathname: "/customer/search", search: params.toString() }} />;
  }
  return <DiscoveryHome />;
}

function CategoryGrid({ categories, searchPath }) {
  const grid = useRef(null);
  const [limit, setLimit] = useState(4);
  const [expanded, setExpanded] = useState(false);

  useLayoutEffect(() => {
    const list = grid.current;
    function measure() {
      const columns = getComputedStyle(list).gridTemplateColumns.split(" ").length;
      setLimit(columns * 2);
    }
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(list);
    return () => observer.disconnect();
  }, []);

  function toggle(event) {
    const button = event.currentTarget;
    const keyboard = event.detail === 0;
    setExpanded(!expanded);
    requestAnimationFrame(() => {
      if (expanded) button.scrollIntoView({ block: "nearest" });
      else if (keyboard) grid.current?.children[limit]?.querySelector("a")?.focus();
    });
  }

  const visible = expanded ? categories : categories.slice(0, limit);
  return (
    <>
      <ul className="chp-categories" id="home-categories" ref={grid}>
        {visible.map((category, index) => (
          <li key={category.id} className={index >= limit ? "chp-extra" : undefined}>
            <Link to={searchPath({ category_id: category.id })} title={category.description || category.name}>
              <strong>{category.name}</strong>
              <span>{category.service_count} {category.service_count === 1 ? "service" : "services"}
                <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                  <path d="M2 8h12m-5-5 5 5-5 5" />
                </svg>
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {categories.length > limit && (
        <button type="button" className="chp-toggle" aria-expanded={expanded} aria-controls="home-categories" onClick={toggle}>
          {expanded ? "Show Less" : "View All Categories"}
        </button>
      )}
    </>
  );
}

function DiscoveryHome() {
  const { account } = useAuth();
  const navigate = useNavigate();
  const { origin, restoring, radiusKm, setRadiusKm } = useDiscoveryLocation();
  const { categories, error } = useMarketplaceCategories();
  const preview = { origin, radiusKm, preview: true };
  const providers = useMarketplacePage(origin ? "providers" : null, 5, preview);
  const services = useMarketplacePage(origin ? "services" : null, 4, preview);

  function searchPath(criteria = {}) {
    const params = new URLSearchParams(criteria);
    if (origin) params.set("radius_km", radiusKm);
    return { pathname: "/customer/search", search: params.toString() };
  }

  function quickSearch(event) {
    event.preventDefault();
    const keyword = new FormData(event.currentTarget).get("keyword").trim();
    if (!origin) return;
    navigate(searchPath(keyword ? { keyword } : {}));
  }

  return (
    <div className="msp-page chp-home">
      <header className="chp-welcome">
        <h1>Welcome{account.name ? `, ${account.name}` : ""}</h1>
        <p>Find local help, compare providers and book services together.</p>
        <form role="search" className="chp-search" onSubmit={quickSearch}>
          <input type="search" aria-label="Find a service" name="keyword" placeholder="What service do you need?" />
          <button disabled={!origin} className="msp-btn msp-btn--primary">Search</button>
        </form>
        <DiscoveryLocationControls radiusKm={radiusKm} onRadiusChange={setRadiusKm} />
      </header>

      <section>
        <div className="chp-heading">
          <h2>Service categories</h2>
          <Link to={searchPath()}>View All Services</Link>
        </div>
        {error ? <p role="alert">Categories unavailable. You can still search for a service.</p>
          : !categories ? <p role="status">Loading categories…</p>
          : <CategoryGrid categories={categories} searchPath={searchPath} />}
      </section>

      <section className="chp-assistant">
        <div>
          <h2>Not sure what to book?</h2>
          <p>Describe the problem and the AI assistant can suggest services.</p>
        </div>
        <Link to={assistantPath} className="msp-btn msp-btn--primary">Ask the AI assistant</Link>
      </section>

      <section>
        <div className="chp-heading">
          <h2>Top five providers near you</h2>
          <Link to={searchPath({ by: "providers" })}>View All Providers</Link>
        </div>
        {!origin && !restoring ? <p>Choose a location to see nearby providers.</p>
          : <MarketplaceCards kind="providers" result={providers} empty={`No providers within ${radiusKm} km.`} />}
      </section>

      <section>
        <div className="chp-heading">
          <h2>Explore services</h2>
          <Link to={searchPath()}>View All Services</Link>
        </div>
        {origin ? <MarketplaceCards kind="services" result={services}
          empty={`No services within ${radiusKm} km. Try a wider radius.`} /> : <p>Select a location to see services.</p>}
      </section>

      <section className="chp-guide">
        <h2>How booking works</h2>
        <ol>
          <li>Choose one or more services from a provider.</li>
          <li>Pick a time, describe the job and review the price before confirming.</li>
          <li>Check the work before sharing your completion OTP. Pay through KaajShongi.</li>
        </ol>
      </section>
    </div>
  );
}
