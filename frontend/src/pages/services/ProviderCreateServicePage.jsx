
import "./ProviderServiceForm.css";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getJson, postJson, postForm } from "../../services/api.js";
import { useAuth } from "../../hooks/useAuth.js";

const MAX_IMAGES = 5;
const MAX_FILE_SIZE = 5 * 1024 * 1024;
const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];

export default function ProviderCreateServicePage() {
  const { account } = useAuth();
  const navigate = useNavigate();

  const [categories, setCategories] = useState([]);
  const [isLoadingCategories, setIsLoadingCategories] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [createdServiceId, setCreatedServiceId] = useState(null);

  const [formData, setFormData] = useState({
    category_id: "",
    service_name: "",
    description: "",
    price: "",
    included_details: "",
    excluded_details: "",
  });

  useEffect(() => {
    let isCurrent = true;

    async function loadCategories() {
      try {
        const data = await getJson("/api/marketplace/categories");

        if (isCurrent) {
          setCategories(data.categories || []);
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

    if (selectedFiles.length + newFiles.length > MAX_IMAGES) {
      setError("You can upload a maximum of 5 portfolio images.");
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

  function removeImage(index) {
    setSelectedFiles((previous) =>
      previous.filter((_, fileIndex) => fileIndex !== index)
    );
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");

    if (!createdServiceId) {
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
    }

    setIsSubmitting(true);

    try {
      let serviceId = createdServiceId;

      if (!serviceId) {
        const createdService = await postJson(
          "/api/services",
          {
            ...formData,
            service_name: formData.service_name.trim(),
            price: Number(formData.price),
            description: formData.description.trim() || null,
            included_details: formData.included_details.trim() || null,
            excluded_details: formData.excluded_details.trim() || null,
          },
          { authenticated: true }
        );

        serviceId = createdService.service_id;
        setCreatedServiceId(serviceId);
      }

      if (!serviceId) {
        throw new Error(
          "Service was created, but its ID was not returned."
        );
      }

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
