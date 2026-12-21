import "./ProviderServiceForm.css";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { MAX_IMAGES, useServiceForm, validateService } from "../../hooks/useServiceForm.js";
import { getMarketplaceCategories } from "../../services/marketplaceService.js";
import { deletePortfolioImage, getProviderService, updateService, uploadPortfolio } from "../../services/providerService.js";
import { useAuth } from "../../hooks/useAuth.js";
import { landingPaths } from "../../routes/landingPath.js";

export default function ProviderEditServicePage() {
  const { account } = useAuth();
  const { serviceId } = useParams();
  const navigate = useNavigate();

  const [categories, setCategories] = useState([]);
  const [existingImages, setExistingImages] = useState([]);
  const { formData, setFormData, handleChange, selectedFiles, selectImages, removeImage } = useServiceForm();

  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [deletingImageId, setDeletingImageId] = useState(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (account?.role !== "provider") {
      return;
    }

    let isCurrent = true;

    async function loadData() {
      try {
        const [service, categoryData] = await Promise.all([
          getProviderService(serviceId),
          getMarketplaceCategories(),
        ]);

        if (!isCurrent) return;

        if (!service.active) {
          throw new Error("Reactivate this service before editing it.");
        }

        if (service.provider_id !== account.id) {
          throw new Error("You cannot edit another provider's service.");
        }

        setFormData({
          category_id: service.category_id || "",
          service_name: service.service_name || "",
          description: service.description || "",
          price: service.price ?? "",
          included_details: service.included_details || "",
          excluded_details: service.excluded_details || "",
        });

        setCategories(categoryData);
        setExistingImages(service.portfolio || []);
      } catch (err) {
        if (isCurrent) {
          setError(err.message || "Unable to load service.");
        }
      } finally {
        if (isCurrent) {
          setIsLoading(false);
        }
      }
    }

    loadData();

    return () => {
      isCurrent = false;
    };
  }, [account?.id, account?.role, serviceId, setFormData]);

  function handleImageSelection(event) {
    setError(selectImages(event.target, existingImages.length));
    setMessage("");
  }

  async function removeExistingImage(image) {
    const confirmed = window.confirm(
      "Are you sure you want to delete this portfolio image?"
    );

    if (!confirmed) return;

    setError("");
    setMessage("");
    setDeletingImageId(image.id);

    try {
      await deletePortfolioImage(serviceId, image.id);

      setExistingImages((previous) =>
        previous.filter((item) => item.id !== image.id)
      );

      setMessage("Portfolio image deleted successfully.");
    } catch (err) {
      setError(err.message || "Unable to delete image.");
    } finally {
      setDeletingImageId(null);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setMessage("");

    const validationError = validateService(formData);
    if (validationError) {
      setError(validationError);
      return;
    }

    if (existingImages.length + selectedFiles.length > MAX_IMAGES) {
      setError("A service can have a maximum of 5 portfolio images.");
      return;
    }

    setIsSubmitting(true);

    try {
      await updateService(serviceId, formData);

      if (selectedFiles.length > 0) {
        await uploadPortfolio(serviceId, selectedFiles);
      }

      navigate(landingPaths.provider);
    } catch (err) {
      setError(
        err.message || "Unable to save service changes."
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  if (account?.role !== "provider") {
    return <p>Only providers can edit services.</p>;
  }

  if (isLoading) {
    return (
      <main className="create-service-page">
        <p role="status">Loading service information...</p>
      </main>
    );
  }

  if (error && !formData.service_name) {
    return (
      <main className="create-service-page">
        <Link to="/provider/services">← Back to My Services</Link>
        <p role="alert">{error}</p>
      </main>
    );
  }

  return (
    <main className="create-service-page">
      <Link to="/provider/services">← Back to My Services</Link>

      <h1>Edit Service</h1>
      <p>Update your service information and portfolio images.</p>

      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}

      <form onSubmit={handleSubmit}>
        <label htmlFor="category_id">Service Category</label>
        <select
          id="category_id"
          name="category_id"
          value={formData.category_id}
          onChange={handleChange}
          required
        >
          <option value="">Select a category</option>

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
        />

        <label htmlFor="description">Description</label>
        <textarea
          id="description"
          name="description"
          value={formData.description}
          onChange={handleChange}
          rows={4}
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
        />

        <label htmlFor="included_details">What's Included?</label>
        <textarea
          id="included_details"
          name="included_details"
          value={formData.included_details}
          onChange={handleChange}
          rows={3}
        />

        <label htmlFor="excluded_details">What's Not Included?</label>
        <textarea
          id="excluded_details"
          name="excluded_details"
          value={formData.excluded_details}
          onChange={handleChange}
          rows={3}
        />

        <section className="portfolio-upload">
          <h2>Portfolio Images</h2>

          <p>
            You can keep, remove or add images.
            Maximum 5 images in total, 5 MB each.
          </p>

          <div className="portfolio-upload__previews">
            {existingImages.map((image) => (
              <div
                className="portfolio-upload__preview"
                key={image.id}
              >
                <img
                  loading="lazy"
                  src={image.file_location}
                  alt="Existing portfolio"
                />

                <button
                  type="button"
                  onClick={() => removeExistingImage(image)}
                  disabled={isSubmitting || deletingImageId === image.id}
                >
                  {deletingImageId === image.id ? "Deleting..." : "Remove"}
                </button>
              </div>
            ))}

            {selectedFiles.map((item, index) => (
              <div
                className="portfolio-upload__preview"
                key={`${item.file.name}-${index}`}
              >
                <img
                  src={item.preview}
                  alt={`New portfolio preview ${index + 1}`}
                />

                <button
                  type="button"
                  onClick={() => removeImage(index)}
                  disabled={isSubmitting}
                >
                  Remove
                </button>

                <span>{item.file.name}</span>
              </div>
            ))}
          </div>

          <label htmlFor="portfolio_images">
            Add More Images
          </label>

          <input
            id="portfolio_images"
            type="file"
            accept="image/jpeg,image/png,image/webp"
            multiple
            onChange={handleImageSelection}
            disabled={
              existingImages.length + selectedFiles.length >= MAX_IMAGES ||
              isSubmitting
            }
          />

          <p>
            {existingImages.length + selectedFiles.length} of {MAX_IMAGES} images
          </p>
        </section>

        <button type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Saving Changes..." : "Save Changes"}
        </button>
      </form>
    </main>
  );
}
