import "./ProviderServiceForm.css";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { MAX_IMAGES, useServiceForm, validateService } from "../../hooks/useServiceForm.js";
import { getMarketplaceCategories } from "../../services/marketplaceService.js";
import { createService, uploadPortfolio } from "../../services/providerService.js";
import { useAuth } from "../../hooks/useAuth.js";

export default function ProviderCreateServicePage() {
  const { account } = useAuth();
  const navigate = useNavigate();

  const [categories, setCategories] = useState([]);
  const [isLoadingCategories, setIsLoadingCategories] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const { formData, handleChange, selectedFiles, selectImages, removeImage } = useServiceForm();
  const [createdServiceId, setCreatedServiceId] = useState(null);

  useEffect(() => {
    let isCurrent = true;

    async function loadCategories() {
      try {
        const data = await getMarketplaceCategories();

        if (isCurrent) {
          setCategories(data);
        }
      } catch (err) {
        if (isCurrent) {
          setError(err.message || "Unable to load categories.");
        }
      } finally {
        if (isCurrent) {
          setIsLoadingCategories(false);
        }
      }
    }

    loadCategories();

    return () => {
      isCurrent = false;
    };
  }, []);

  function handleImageSelection(event) {
    setError(selectImages(event.target));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");

    const validationError = createdServiceId ? "" : validateService(formData);
    if (validationError) {
      setError(validationError);
      return;
    }

    setIsSubmitting(true);

    try {
      let serviceId = createdServiceId;

      if (!serviceId) {
        const createdService = await createService(formData);

        serviceId = createdService.service_id;
        setCreatedServiceId(serviceId);
      }

      if (!serviceId) {
        throw new Error(
          "Service was created, but its ID was not returned."
        );
      }

      if (selectedFiles.length > 0) {
        await uploadPortfolio(serviceId, selectedFiles);
      }

      navigate("/provider/services");
    } catch (err) {
      setError(
        err.message || "Unable to complete service creation."
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  if (account?.role !== "provider") {
    return <p>Only providers can create services.</p>;
  }

  return (
    <main className="create-service-page">
      <Link to="/provider/services">← Back to My Services</Link>

      <h1>Create a Service</h1>
      <p>Tell customers about the service you provide.</p>

      {error && <p role="alert">{error}</p>}

      {createdServiceId && (
        <p role="status">
          Your service has been created. You can retry the image
          upload without creating another service.
        </p>
      )}

      <form onSubmit={handleSubmit}>
        <label htmlFor="category_id">Service Category</label>
        <select
          id="category_id"
          name="category_id"
          value={formData.category_id}
          onChange={handleChange}
          required
          disabled={isLoadingCategories || !!createdServiceId}
        >
          <option value="">
            {isLoadingCategories
              ? "Loading categories..."
              : "Select a category"}
          </option>

          {categories.map((category) => (
            <option key={category.id} value={category.id}>
              {category.name}
            </option>
          ))}
        </select>

        <label htmlFor="service_name">Service Name</label>
        <input
          id="service_name"
          name="service_name"
          type="text"
          value={formData.service_name}
          onChange={handleChange}
          maxLength={150}
          required
          disabled={!!createdServiceId}
          placeholder="e.g. Home Cleaning"
        />

        <label htmlFor="description">Description</label>
        <textarea
          id="description"
          name="description"
          value={formData.description}
          onChange={handleChange}
          placeholder="Describe your service..."
          rows={4}
          disabled={!!createdServiceId}
        />

        <label htmlFor="price">Service Price (৳)</label>
        <input
          id="price"
          name="price"
          type="number"
          value={formData.price}
          onChange={handleChange}
          min="0"
          step="0.01"
          required
          disabled={!!createdServiceId}
          placeholder="Enter your price"
        />

        <label htmlFor="included_details">What's Included?</label>
        <textarea
          id="included_details"
          name="included_details"
          value={formData.included_details}
          onChange={handleChange}
          placeholder="List what customers will receive..."
          rows={3}
          disabled={!!createdServiceId}
        />

        <label htmlFor="excluded_details">What's Not Included?</label>
        <textarea
          id="excluded_details"
          name="excluded_details"
          value={formData.excluded_details}
          onChange={handleChange}
          placeholder="List what is not included..."
          rows={3}
          disabled={!!createdServiceId}
        />

        <section className="portfolio-upload">
          <h2>Portfolio Images</h2>

          <p>
            Show customers examples of your work. Images are optional.
          </p>

          <p>
            Maximum 5 images · JPEG, PNG or WebP · 5 MB per image
          </p>

          <label htmlFor="portfolio_images">
            Choose Images
          </label>

          <input
            id="portfolio_images"
            type="file"
            accept="image/jpeg,image/png,image/webp"
            multiple
            onChange={handleImageSelection}
            disabled={
              selectedFiles.length >= MAX_IMAGES || isSubmitting
            }
          />

          <div className="portfolio-upload__previews">
            {selectedFiles.map((item, index) => (
              <div
                className="portfolio-upload__preview"
                key={`${item.file.name}-${index}`}
              >
                <img
                  src={item.preview}
                  alt={`Portfolio preview ${index + 1}`}
                />

                <button
                  type="button"
                  onClick={() => removeImage(index)}
                  disabled={isSubmitting}
                  aria-label={`Remove ${item.file.name}`}
                >
                  Remove
                </button>

                <span>{item.file.name}</span>
              </div>
            ))}
          </div>

          <p>
            {selectedFiles.length} of {MAX_IMAGES} images selected
          </p>
        </section>

        <button
          type="submit"
          disabled={isSubmitting || isLoadingCategories}
        >
          {isSubmitting
            ? "Publishing..."
            : createdServiceId
              ? "Retry Image Upload"
              : "Publish Service"}
        </button>
      </form>
    </main>
  );
}
