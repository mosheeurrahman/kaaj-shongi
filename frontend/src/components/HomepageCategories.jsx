export default function HomepageCategories({ status, categories, retry }) {
  return (
    <section className="homepage-categories" aria-labelledby="categories-title">
      <h2 id="categories-title">Service categories</h2>

      {status === "loading" && <p role="status">Loading service categories…</p>}

      {status === "error" && (
        <div>
          <p role="alert">Couldn’t load service categories.</p>
          <button className="refresh-button" type="button" onClick={retry}>
            Try again
          </button>
        </div>
      )}

      {status === "loaded" && (
        categories.length === 0 ? (
          <p role="status">No service categories are available right now.</p>
        ) : (
          <ul className="category-grid">
            {categories.map((category) => (
              <li key={category.id} className="category-card">
                <h3>{category.name}</h3>
                {category.description?.trim() && <p>{category.description}</p>}
              </li>
            ))}
          </ul>
        )
      )}
    </section>
  );
}
