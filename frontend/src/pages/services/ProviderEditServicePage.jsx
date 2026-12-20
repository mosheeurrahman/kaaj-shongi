
import "./ProviderServiceForm.css";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  getJson,
  putJson,
  postForm,
  deleteJson,
} from "../../services/api.js";
import { useAuth } from "../../hooks/useAuth.js";
import { landingPaths } from "../../routes/landingPath.js";

const MAX_IMAGES = 5;
const MAX_FILE_SIZE = 5 * 1024 * 1024;
const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];

export default function ProviderEditServicePage() {
  const { account } = useAuth();
  const { serviceId } = useParams();
  const navigate = useNavigate();

  const [categories, setCategories] = useState([]);
  const [existingImages, setExistingImages] = useState([]);
  const [selectedFiles, setSelectedFiles] = useState([]);

  const [formData, setFormData] = useState({
    category_id: "",
    service_name: "",
    description: "",
    price: "",
    included_details: "",
    excluded_details: "",
  });

  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [deletingImageId, setDeletingImageId] = useState(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const selectedFilesRef = useRef(selectedFiles);

  useEffect(() => {
    selectedFilesRef.current = selectedFiles;
  }, [selectedFiles]);

  useEffect(() => {
    return () => {
      selectedFilesRef.current.forEach((item) => {
        URL.revokeObjectURL(item.preview);
      });
    };
  }, []);

  useEffect(() => {
    if (account?.role !== "provider") {
      return;
    }

    let isCurrent = true;

    async function loadData() {
      try {
        const [service, categoryData] = await Promise.all([
          getJson(`/api/provider/services/${serviceId}`, { authenticated: true }),
          getJson("/api/marketplace/categories"),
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

        setCategories(categoryData.categories || []);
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
  }, [account?.id, account?.role, serviceId]);

  function handleChange(event) {
    const { name, value } = event.target;

    setFormData((previous) => ({
      ...previous,
      [name]: value,
    }));
  }

  function handleImageSelection(event) {
    const newFiles = Array.from(event.target.files || []);
    event.target.value = "";

    setError("");
    setMessage("");

    if (existingImages.length + selectedFiles.length + newFiles.length > MAX_IMAGES) {
      setError("A service can have a maximum of 5 portfolio images.");
      return;
    }

    for (const file of newFiles) {
      if (!ALLOWED_TYPES.includes(file.type)) {
        setError("Only JPEG, PNG and WebP images are allowed.");
        return;
      }

      if (file.size > MAX_FILE_SIZE) {
        setError(`${file.name} exceeds the 5 MB file size limit.`);
        return;
      }
    }

    const filesWithPreviews = newFiles.map((file) => ({
      file,
      preview: URL.createObjectURL(file),
    }));

    setSelectedFiles((previous) => [
      ...previous,
      ...filesWithPreviews,
    ]);
  }

  function removeSelectedImage(index) {
    setSelectedFiles((previous) =>
      previous.filter((_, fileIndex) => fileIndex !== index)
    );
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
      await deleteJson(
        `/api/services/${serviceId}/portfolio/${image.id}`,
        { authenticated: true }
      );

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

    if (!formData.category_id) {
      setError("Please select a service category.");
      return;
    }

    if (!formData.service_name.trim()) {
      setError("Please enter a service name.");
      return;
    }

    if (formData.price === "" || Number(formData.price) < 0) {
      setError("Please enter a valid service price.");
      return;
    }

    if (existingImages.length + selectedFiles.length > MAX_IMAGES) {
      setError("A service can have a maximum of 5 portfolio images.");
      return;
    }

    setIsSubmitting(true);

    try {
      await putJson(
        `/api/services/${serviceId}`,
        {
          category_id: formData.category_id,
          service_name: formData.service_name.trim(),
          description: formData.description.trim() || null,
          price: Number(formData.price),
          included_details: formData.included_details.trim() || null,
          excluded_details: formData.excluded_details.trim() || null,
        },
        { authenticated: true }
      );

      if (selectedFiles.length > 0) {
        const uploadData = new FormData();

        selectedFiles.forEach(({ file }) => {
          uploadData.append("files", file);
        });

        await postForm(
          `/api/services/${serviceId}/portfolio`,
          uploadData,
          { authenticated: true }
        );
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
                  onClick={() => removeSelectedImage(index)}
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
