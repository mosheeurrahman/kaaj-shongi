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

function DiscoveryHome() {
  const { account } = useAuth();
  const navigate = useNavigate();
  const { origin, restoring, radiusKm, setRadiusKm } = useDiscoveryLocation();
  const { categories, error } = useMarketplaceCategories();
  const preview = { origin, radiusKm, preview: true };
  const providers = useMarketplacePage(origin ? "providers" : null, 5, preview);
  const services = useMarketplacePage(restoring ? null : "services", 4, preview);

  function searchPath(criteria = {}) {
    const params = new URLSearchParams(criteria);
    if (origin) params.set("radius_km", radiusKm);
    return { pathname: "/customer/search", search: params.toString() };
  }

  function quickSearch(event) {
    event.preventDefault();
    const keyword = new FormData(event.currentTarget).get("keyword").trim();
    navigate(searchPath(keyword ? { keyword } : {}));
  }

  return (
    <div className="msp-page chp-home">
      <header className="chp-welcome">
        <h1>Welcome{account.name ? `, ${account.name}` : ""}</h1>
        <p>Find local help, compare providers and book services together.</p>
        <form role="search" className="chp-search" onSubmit={quickSearch}>
          <input type="search" aria-label="Find a service" name="keyword" placeholder="What service do you need?" />
          <button className="msp-btn msp-btn--primary">Search</button>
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
          : <ul className="chp-categories">
            {categories.map((category) => (
              <li key={category.id}>
                <Link to={searchPath({ category_id: category.id })} title={category.description || undefined}>
                  <strong>{category.name}</strong>
                  <span>{category.service_count} {category.service_count === 1 ? "service" : "services"} →</span>
                </Link>
              </li>
            ))}
          </ul>}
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
        {!origin && !restoring ? <p>Choose a location and enable distance filtering to see nearby providers.</p>
          : <MarketplaceCards kind="providers" result={providers} empty={`No providers within ${radiusKm} km.`} />}
      </section>

      <section>
        <div className="chp-heading">
          <h2>Explore services</h2>
          <Link to={searchPath()}>View All Services</Link>
        </div>
        <MarketplaceCards kind="services" result={services}
          empty={origin ? `No services within ${radiusKm} km. Try a wider radius.` : "No available services."} />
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
