import { useState } from "react";
import ProviderListing from "./ProviderListing.jsx";
import ServiceListing from "./ServiceListing.jsx";

export default function SearchPage({ categories, categoryStatus, initialCategory, onViewService, onViewProvider }) {
  const [searchType, setSearchType] = useState("services");
  const searchProps = { categories, categoryStatus, initialCategory, onViewProvider };

  return (
    <>
      <header className="page-heading">
        <h1>Search the marketplace</h1>
        <p>Find a specific service or compare providers in your area.</p>
      </header>
      <div className="search-switch" role="group" aria-label="Search for">
        <button type="button" aria-pressed={searchType === "services"} onClick={() => setSearchType("services")}>Services</button>
        <button type="button" aria-pressed={searchType === "providers"} onClick={() => setSearchType("providers")}>Providers</button>
      </div>
      <div hidden={searchType !== "services"}>
        <ServiceListing {...searchProps} onViewService={onViewService} />
      </div>
      <div hidden={searchType !== "providers"}>
        <ProviderListing {...searchProps} />
      </div>
    </>
  );
}
