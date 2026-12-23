import { useState } from "react";
import { saveStatement } from "../../services/bookingRequestService.js";
import { MAX_DISPUTE_DESCRIPTION } from "../../utils/customerBookingDisputes.js";
import BookingImagePicker from "./BookingImagePicker.jsx";

export default function StatementForm({ bookingId, disputeId, onUpdated, disabled = false }) {
  const [description, setDescription] = useState("");
  const [files, setFiles] = useState([]);
  const [fileError, setFileError] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const text = description.trim();
  const ready = text && !text.includes("\0") && !fileError && files.length <= 1 && !busy && !disabled;

  async function submit(event) {
    event.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError("");
    try {
      await saveStatement(bookingId, disputeId, text, files);
      onUpdated();
    } catch (failure) {
      setError(failure.message || "Could not save. Refresh to check the latest status.");
      if (failure.status === 409) onUpdated();
    } finally {
      setBusy(false);
    }
  }

  return <form className="booking-disputes__item" onSubmit={submit}>
    <label className="booking-management__reason">
      {disputeId ? "Explain what happened. Only you and administrators can see your response." : "Describe the problem with your service"}
      <textarea required rows={4} maxLength={MAX_DISPUTE_DESCRIPTION} disabled={busy} value={description}
        onChange={(event) => setDescription(event.target.value)} />
    </label>
    <BookingImagePicker label="One optional supporting image" files={files} onChange={setFiles}
      error={fileError} onError={setFileError} limit={1} disabled={busy} />
    {error && <p role="alert">{error}</p>}
    <button className="booking-management__button booking-management__action" disabled={!ready}>
      {busy ? "Saving…" : disputeId ? "Submit final response" : "Save complaint draft"}
    </button>
  </form>;
}
