import { useEffect, useState } from "react";
import { apiRequest } from "../services/api.js";
import { formatPrice } from "../utils/formatPrice.js";
import PageLink from "./PageLink.jsx";

const PAGE_SIZE = 5;
const loading = { status: "loading", items: [], hasNext: false };

export default function CustomerHome({ categories, categoryStatus, retryCategories, navigate }) {
  const [categoryPage, setCategoryPage] = useState(0);
  const offset = categoryPage * PAGE_SIZE;

  return (
    <div className="customer-home">
      <header className="page-heading home-heading">
        <h1>Find the right help.</h1>
        <p>Browse local services and find a provider for your next job.</p>
        <PageLink to="/search" navigate={navigate} className="refresh-button service-search-button">Search marketplace</PageLink>
      </header>
      <HomeRow title="Service categories" id="home-categories" status={categoryStatus}
        items={categories.slice(offset, offset + PAGE_SIZE)} page={categoryPage}
        hasNext={categories.length > offset + PAGE_SIZE} onPage={setCategoryPage} onRetry={retryCategories}
        keyFor={(category) => category.id} renderItem={(category) => (
          <PageLink to={`/search?${new URLSearchParams({ category_id: category.id })}`} navigate={navigate}>
            <strong>{category.name}</strong>
            {category.description && <span>{category.description}</span>}
          </PageLink>
        )} />
      <MarketplaceRow title="Browse services" id="home-services" type="services"
        endpoint="/api/marketplace/services/search" keyFor={(service) => service.service_id}
        renderItem={(service) => (
          <PageLink to={`/services/${encodeURIComponent(service.service_id)}`} navigate={navigate}>
            <strong>{service.service_name}</strong>
            <span>{service.category_name}</span>
            <span className="home-row-price">{formatPrice(service.price)}</span>
          </PageLink>
        )} />
      <MarketplaceRow title="Browse providers" id="home-providers" type="providers"
        endpoint="/api/marketplace/providers" keyFor={(provider) => provider.id}
        renderItem={(provider) => (
          <PageLink to={`/providers/${encodeURIComponent(provider.id)}`} navigate={navigate}>
            <strong>{provider.name}</strong>
            {provider.address && <span>{provider.address}</span>}
            <span>{provider.service_count} {provider.service_count === 1 ? "service" : "services"}</span>
          </PageLink>
        )} />
    </div>
  );
}

function MarketplaceRow({ endpoint, type, ...row }) {
  const [page, setPage] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState(loading);

  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({ limit: PAGE_SIZE + 1, offset: page * PAGE_SIZE });

    async function load() {
      try {
        const data = await apiRequest(`${endpoint}?${query}`, { signal: controller.signal, cache: "no-store" });
        const items = data?.[type];
        if (!Array.isArray(items)) throw new Error("Invalid marketplace response");
        if (!controller.signal.aborted) {
          setResult({ status: "loaded", items: items.slice(0, PAGE_SIZE), hasNext: items.length > PAGE_SIZE });
        }
      } catch {
        if (!controller.signal.aborted) setResult({ ...loading, status: "error" });
      }
    }

    void load();
    return () => controller.abort();
  }, [attempt, endpoint, page, type]);

  function changePage(nextPage) {
    setResult(loading);
    setPage(nextPage);
  }

  function retry() {
    setResult(loading);
    setAttempt((previous) => previous + 1);
  }

  return <HomeRow {...row} {...result} page={page} onPage={changePage} onRetry={retry} />;
}

function HomeRow({ title, id, status, items, page, hasNext, onPage, onRetry, keyFor, renderItem }) {
  return (
    <section className="home-row" aria-labelledby={id}>
      <div className="home-row-heading">
        <h2 id={id}>{title}</h2>
        <nav className="service-pagination" aria-label={`${title} pages`}>
          <button className="refresh-button" type="button" disabled={page === 0 || status === "loading"}
            onClick={() => onPage(page - 1)}>Previous</button>
          <span aria-live="polite">Page {page + 1}</span>
          <button className="refresh-button" type="button" disabled={!hasNext || status !== "loaded"}
            onClick={() => onPage(page + 1)}>Next</button>
        </nav>
      </div>
      {status === "loading" && <p role="status">Loading…</p>}
      {status === "error" && (
        <div className="home-row-feedback">
          <p role="alert">Couldn’t load this section.</p>
          <button className="refresh-button" type="button" onClick={onRetry}>Try again</button>
        </div>
      )}
      {status === "loaded" && (items.length ? (
        <ul className="home-row-items">{items.map((item) => <li key={keyFor(item)}>{renderItem(item)}</li>)}</ul>
      ) : <p role="status">Nothing to show on this page.</p>)}
    </section>
  );
}
