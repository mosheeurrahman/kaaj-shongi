// After creation, lock the saved fields while the provider retries any failed image uploads.
export default function ProviderServiceFields({
  formData, handleChange, categories, creating = false, loadingCategories = false, locked = false,
}) {
  return (
    <>
      <label htmlFor="category_id">Service Category</label>
      <select id="category_id" name="category_id" value={formData.category_id} onChange={handleChange}
        required disabled={loadingCategories || locked}>
        <option value="">{loadingCategories ? "Loading categories..." : "Select a category"}</option>
        {categories.map((category) => (
          <option key={category.id} value={category.id}>{category.name}</option>
        ))}
      </select>

      <label htmlFor="service_name">Service Name</label>
      <input id="service_name" name="service_name" type="text" value={formData.service_name}
        onChange={handleChange} maxLength={150} required disabled={locked}
        placeholder={creating ? "e.g. Home Cleaning" : undefined} />

      <label htmlFor="description">Description</label>
      <textarea id="description" name="description" value={formData.description} onChange={handleChange}
        rows={4} disabled={locked} placeholder={creating ? "Describe your service..." : undefined} />

      <label htmlFor="price">Service Price (৳)</label>
      <input id="price" name="price" type="number" value={formData.price} onChange={handleChange}
        min="0" step="0.01" required disabled={locked} placeholder={creating ? "Enter your price" : undefined} />

      <label htmlFor="included_details">What's Included?</label>
      <textarea id="included_details" name="included_details" value={formData.included_details}
        onChange={handleChange} rows={3} disabled={locked}
        placeholder={creating ? "List what customers will receive..." : undefined} />

      <label htmlFor="excluded_details">What's Not Included?</label>
      <textarea id="excluded_details" name="excluded_details" value={formData.excluded_details}
        onChange={handleChange} rows={3} disabled={locked}
        placeholder={creating ? "List what is not included..." : undefined} />
    </>
  );
}
