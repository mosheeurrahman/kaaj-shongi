import { useState } from "react";
import "./ServiceAttachmentCarousel.css";

function AttachmentImage({ url, alt, onRetry }) {
  const [state, setState] = useState("loading");

  return (
    <div className="booking-management__image-frame">
      {url && state === "loading" && <p role="status">Loading image…</p>}
      {!url || state === "error" ? (
        <div>
          <p role="alert">{url ? "Could not load this image." : "This image is unavailable."}</p>
          <button type="button" className="booking-management__button" onClick={onRetry}>
            Retry image
          </button>
        </div>
      ) : (
        <img
          src={url}
          alt={alt}
          referrerPolicy="no-referrer"
          className={state === "loading" ? "booking-management__image--loading" : undefined}
          onLoad={() => setState("ready")}
          onError={() => setState("error")}
        />
      )}
    </div>
  );
}

export default function ServiceAttachmentCarousel({ serviceName, images, onRetry }) {
  const [position, setPosition] = useState(0);
  if (images.length === 0) return <p>No images attached.</p>;

  const index = Math.min(position, images.length - 1);
  const image = images[index];

  return (
    <div className="booking-management__gallery" role="group" aria-label={`Attachments for ${serviceName}`}>
      <AttachmentImage
        key={`${index}:${image.url ?? ""}`}
        url={image.url}
        alt={`Attachment ${index + 1} for ${serviceName}`}
        onRetry={onRetry}
      />
      <div className="booking-management__gallery-controls">
        {images.length > 1 && (
          <button
            type="button"
            className="booking-management__button"
            aria-label={`Previous image for ${serviceName}`}
            disabled={index === 0}
            onClick={() => setPosition(index - 1)}
          >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <path d="m15 18-6-6 6-6" />
            </svg>
          </button>
        )}
        <span aria-live="polite">{index + 1} / {images.length}</span>
        {images.length > 1 && (
          <button
            type="button"
            className="booking-management__button"
            aria-label={`Next image for ${serviceName}`}
            disabled={index === images.length - 1}
            onClick={() => setPosition(index + 1)}
          >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <path d="m9 18 6-6-6-6" />
            </svg>
          </button>
        )}
      </div>
    </div>
  );
}
