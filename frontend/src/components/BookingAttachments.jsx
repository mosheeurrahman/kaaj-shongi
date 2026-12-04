import { useEffect, useId, useRef, useState } from "react";
import { useAuth } from "../auth/useAuth.js";
import {
  getProblemImages, PROBLEM_IMAGE_TYPES, uploadProblemImages, validateProblemImages,
} from "../services/bookingAttachments.js";
import { formRequestErrors } from "../utils/formRequestErrors.js";

export default function BookingAttachments({ booking, allowUpload = true }) {
  const titleId = useId();
  return (
    <section className="booking-attachments" aria-labelledby={titleId}>
      <h3 id={titleId}>Problem images</h3>
      {allowUpload && <p>Choose up to 5 JPEG, PNG, or WebP images per upload. Each image can be up to 5 MiB.</p>}
      {booking.services.map((service) => (
        <ServiceAttachments
          key={service.service_id}
          service={service}
          bookingId={booking.booking_id}
          pending={booking.status === "pending"}
          allowUpload={allowUpload}
        />
      ))}
    </section>
  );
}

function ServiceAttachments({ service, bookingId, pending, allowUpload }) {
  const { authenticatedRequest } = useAuth();
  const serviceId = service.service_id;
  const id = useId();
  const input = useRef(null);
  const upload = useRef(null);
  const autoRefreshUsed = useRef(false);
  const [files, setFiles] = useState([]);
  const [revision, setRevision] = useState(0);
  const [gallery, setGallery] = useState({ status: "loading", urls: [] });
  const [previewError, setPreviewError] = useState("");
  const [fileError, setFileError] = useState("");
  const [notice, setNotice] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [blocked, setBlocked] = useState(false);
  const [uncertainCount, setUncertainCount] = useState(undefined);

  useEffect(() => () => upload.current?.abort(), []);

  useEffect(() => {
    const controller = new AbortController();

    async function loadGallery() {
      try {
        const images = await getProblemImages(authenticatedRequest, bookingId, serviceId, controller.signal);
        if (!controller.signal.aborted) {
          setPreviewError("");
          setGallery({ status: "loaded", ...images });
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setGallery({ status: "error", urls: [], message: formRequestErrors(error).message });
        }
      }
    }

    void loadGallery();
    return () => controller.abort();
  }, [authenticatedRequest, bookingId, serviceId, revision]);

  function refreshImages(resetRecovery = true) {
    if (resetRecovery) autoRefreshUsed.current = false;
    setPreviewError("");
    setGallery({ status: "loading", urls: [] });
    setRevision((previous) => previous + 1);
  }

  function handlePreviewError() {
    if (!autoRefreshUsed.current) {
      autoRefreshUsed.current = true;
      refreshImages(false);
    } else {
      setPreviewError(Date.now() >= gallery.expiresAt
        ? "The image links expired. Refresh images to view them."
        : "An image couldn’t be displayed. Refresh images to try again.");
    }
  }

  function selectFiles(event) {
    const selected = Array.from(event.target.files);
    setFiles(selected);
    setFileError(selected.length ? validateProblemImages(selected) : "");
    setNotice(null);
    setUncertainCount(undefined);
  }

  const checkingGallery = uncertainCount !== undefined && gallery.status !== "loaded";
  const newImagesFound = typeof uncertainCount === "number" && gallery.urls.length > uncertainCount;

  async function submit(event) {
    event.preventDefault();
    if (upload.current || !allowUpload || !pending || blocked || checkingGallery || newImagesFound) return;

    const selected = Array.from(input.current.files);
    const error = validateProblemImages(selected);
    setFileError(error);
    if (error) return;

    const previousCount = gallery.status === "loaded" ? gallery.urls.length : null;
    const controller = new AbortController();
    upload.current = controller;
    setUploading(true);
    setNotice(null);
    try {
      const message = await uploadProblemImages(authenticatedRequest, bookingId, serviceId, selected, controller.signal);
      if (controller.signal.aborted) return;
      input.current.value = "";
      setFiles([]);
      setUncertainCount(undefined);
      setNotice({ message, error: false });
      refreshImages();
    } catch (error) {
      if (controller.signal.aborted) return;
      setNotice({ message: formRequestErrors(error).message, error: true });
      if ([403, 404, 409].includes(error?.status)) setBlocked(true);
      // A lost response can leave a successful upload on the server. Refresh the gallery before retrying.
      if (!Number.isInteger(error?.status) || error.status < 400 || error.status === 408 ||
          (error.status >= 500 && error.detail !== "Problem image upload failed")) {
        setUncertainCount(previousCount);
        refreshImages();
      }
    } finally {
      upload.current = null;
      if (!controller.signal.aborted) setUploading(false);
    }
  }

  return (
    <section className="booking-attachment-card" aria-labelledby={`${id}-service`}>
      <h4 id={`${id}-service`}>{service.service_name}</h4>
      {allowUpload && pending && !blocked && (
        <form onSubmit={submit}>
          <div className="account-field">
            <label htmlFor={`${id}-files`}>Choose images for {service.service_name}</label>
            <input
              id={`${id}-files`}
              ref={input}
              type="file"
              accept={PROBLEM_IMAGE_TYPES.join(",")}
              multiple
              disabled={uploading}
              aria-invalid={fileError ? true : undefined}
              aria-describedby={fileError ? `${id}-error` : undefined}
              onChange={selectFiles}
            />
            {fileError && <p id={`${id}-error`} className="account-error" role="alert">{fileError}</p>}
          </div>
          {files.length > 0 && <p>{files.length} {files.length === 1 ? "image" : "images"} selected</p>}
          <button className="refresh-button service-search-button" type="submit"
            disabled={uploading || files.length === 0 || Boolean(fileError) || checkingGallery || newImagesFound}
          >
            {notice?.error ? "Retry upload" : "Upload images"}
          </button>
        </form>
      )}
      {allowUpload && (!pending || blocked) && (
        <p>{blocked ? "Uploads are unavailable for this service." : "Uploads are available while the booking is pending."}</p>
      )}
      {uploading && <p role="status">Uploading images…</p>}
      {notice && <p className={notice.error ? "account-error" : undefined} role={notice.error ? "alert" : "status"}>{notice.message}</p>}
      {uncertainCount !== undefined && (
        <p>
          {newImagesFound
            ? "New images appeared after the interrupted upload. Check the gallery before choosing more files."
            : "The upload may have completed. Check the refreshed gallery before retrying."}
        </p>
      )}

      {gallery.status === "loading" && <p role="status">Loading uploaded images…</p>}
      {gallery.status === "error" && <p className="account-error" role="alert">{gallery.message}</p>}
      {gallery.status === "loaded" && gallery.urls.length === 0 && <p>No images uploaded for this service.</p>}
      {gallery.status === "loaded" && gallery.urls.length > 0 && (
        <ul className="booking-image-grid">
          {gallery.urls.map((url, index) => (
            <li key={url}>
              <img
                src={url}
                alt={`Problem image ${index + 1} for ${service.service_name}`}
                loading="lazy"
                referrerPolicy="no-referrer"
                onError={handlePreviewError}
              />
            </li>
          ))}
        </ul>
      )}
      {previewError && <p className="account-error" role="alert">{previewError}</p>}
      {gallery.status !== "loading" && (
        <button className="refresh-button" type="button" onClick={() => refreshImages()}>Refresh images</button>
      )}
    </section>
  );
}
