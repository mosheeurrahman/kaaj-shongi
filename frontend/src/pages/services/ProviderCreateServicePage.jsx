import "./ProviderServiceForm.css";
import ProviderServiceFields from "./ProviderServiceFields.jsx";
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
    const controller = new AbortController();
    const { signal } = controller;

    async function loadCategories() {
      try {
        const data = await getMarketplaceCategories(signal);

        if (!signal.aborted) {
          setCategories(data);
        }
      } catch (err) {
        if (!signal.aborted) {
          setError(err.message || "Unable to load categories.");
        }
      } finally {
        if (!signal.aborted) {
          setIsLoadingCategories(false);
        }
      }
    }

    loadCategories();

    return () => {
      controller.abort();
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
        <ProviderServiceFields
          categories={categories} formData={formData} handleChange={handleChange}
          creating loadingCategories={isLoadingCategories} locked={Boolean(createdServiceId)}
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
