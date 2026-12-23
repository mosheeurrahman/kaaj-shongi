import { useEffect, useId, useRef } from "react";
import "./BookingImagePicker.css";

export const MAX_BOOKING_IMAGES = 5;
const maxBytes = 5 * 1024 * 1024;
const imageTypes = ["image/jpeg", "image/png", "image/webp"];

function ImagePreview({ file, index, onRemove }) {
  const image = useRef(null);

  useEffect(() => {
    const url = URL.createObjectURL(file);
    image.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [file]);

  return (
    <div className="booking-image-preview">
      <img ref={image} alt={`Selected problem image ${index + 1}`} />
      <button type="button" onClick={onRemove} aria-label={`Remove ${file.name}`}>Remove</button>
      <p>{file.name}</p>
    </div>
  );
}

export default function BookingImagePicker({
  id, label, files, onChange, error, onError, limit = MAX_BOOKING_IMAGES, disabled = false,
}) {
  const generatedId = useId();
  const inputId = id ?? generatedId;

  function select(event) {
    const selected = Array.from(event.target.files);
    event.target.value = "";
    if (!selected.length) return;
    if (selected.length > limit) onError(`Select up to ${limit} images.`);
    else if (selected.some((file) => !imageTypes.includes(file.type))) onError("Only JPEG, PNG and WebP images are allowed.");
    else if (selected.some((file) => !file.size || file.size > maxBytes)) onError("Each image must contain data and be 5 MiB or smaller.");
    else {
      onError("");
      onChange(selected);
    }
  }

  return (
    <fieldset className="booking-image-picker" disabled={disabled}>
      <label htmlFor={inputId}>{label}</label>
      <input id={inputId} type="file" accept={imageTypes.join(",")} multiple={limit > 1} onChange={select}
        aria-describedby={`${inputId}-help`} />
      <p id={`${inputId}-help`} className="booking-image-picker__help">
        {limit === 1 ? "One image can be added. " : `Select up to ${limit} images. `}JPEG, PNG or WebP, up to 5 MiB each.
      </p>
      {error && <div>
        <p className="booking-image-picker__error" role="alert">{error}</p>
        <button type="button" className="booking-management__button"
          onClick={() => { onError(""); onChange([]); }}>Clear image selection</button>
      </div>}
      {files.length > 0 && (
        <div className="booking-image-preview-grid">
          {files.map((file, index) => <ImagePreview key={`${file.name}:${index}`} file={file} index={index}
            onRemove={() => { onError(""); onChange(files.filter((_, position) => position !== index)); }} />)}
        </div>
      )}
    </fieldset>
  );
}
