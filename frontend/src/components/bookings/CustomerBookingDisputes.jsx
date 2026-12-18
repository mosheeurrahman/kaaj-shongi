import { useRef, useState } from "react";
import { submitBookingDispute, uploadBookingDisputeImages } from "../../services/bookingRequestService.js";
import { canRetryDisputeImages, isOpenBookingDispute, MAX_DISPUTE_DESCRIPTION } from "../../utils/customerBookingDisputes.js";
import BookingActionNotice from "./BookingActionNotice.jsx";
import BookingConfirmationDialog from "./BookingConfirmationDialog.jsx";
import BookingDisputes from "./BookingDisputes.jsx";
import BookingImagePicker, { MAX_BOOKING_IMAGES } from "./BookingImagePicker.jsx";

function DisputeEditor({ editor, target, eligible, busy, onClose, onSubmit, returnFocusRef, error }) {
  const [description, setDescription] = useState("");
  const [files, setFiles] = useState(editor.files);
  const [fileError, setFileError] = useState("");
  const isNew = !editor.disputeId;
  const limit = MAX_BOOKING_IMAGES - (target?.attachments.length ?? 0);
  const text = description.trim();
  const invalidText = isNew && (text.length > MAX_DISPUTE_DESCRIPTION || text.includes("\0"));
  const ready = eligible && !busy && !fileError && files.length <= limit
    && (isNew ? Boolean(text) && !invalidText : files.length > 0);

  return (
    <BookingConfirmationDialog title={isNew ? "Report a Problem" : "Add Supporting Images"}
      trigger={editor.trigger} returnFocusRef={returnFocusRef} busy={Boolean(busy)} closeLabel="Cancel" onClose={onClose}
      onSubmit={(event) => { event.preventDefault(); if (ready) onSubmit(text, files); }}
      actions={<button type="submit" className="booking-management__button booking-management__action" disabled={!ready}>
        {busy ?? (isNew ? "Submit Dispute" : "Upload Images")}
      </button>}>
      {isNew && <label className="booking-management__reason">
        Describe the incomplete or unsatisfactory work
        <textarea rows={5} maxLength={MAX_DISPUTE_DESCRIPTION} required value={description} disabled={Boolean(busy)}
          onChange={(event) => setDescription(event.target.value)} />
      </label>}
      {invalidText && <p role="alert" className="booking-details-error">Enter a valid description of up to 4,000 characters.</p>}
      {limit > 0 && <BookingImagePicker label={isNew ? "Supporting images (optional)" : "Supporting images"}
        files={files} onChange={setFiles} error={fileError} onError={setFileError} limit={limit} disabled={Boolean(busy)} />}
      {!eligible && !busy && <p role="status">This action is unavailable while the dispute status is checked or has changed.</p>}
      {error && <p role="alert" className="booking-details-error">{error}</p>}
    </BookingConfirmationDialog>
  );
}

export default function CustomerBookingDisputes({
  bookingId, request, canReport, onRefresh, onUpdated, onAccessDenied, returnFocusRef,
}) {
  const [editor, setEditor] = useState(null);
  const [busy, setBusy] = useState(null);
  const [notice, setNotice] = useState(null);
  const [formError, setFormError] = useState("");
  const [pendingUpload, setPendingUpload] = useState(null);
  const running = useRef(false);
  const current = request.data && !request.error && !request.isLoading;
  const target = editor?.disputeId && request.data?.disputes.find((dispute) => dispute.dispute_id === editor.disputeId);
  const canAdd = (dispute) => current && isOpenBookingDispute(dispute) && dispute.attachments.length < MAX_BOOKING_IMAGES;
  const eligible = editor?.disputeId ? canAdd(target) : canReport;

  function openEditor(trigger, dispute, files = []) {
    setFormError("");
    setEditor({ trigger, disputeId: dispute?.dispute_id, files });
  }

  async function save(description, files) {
    if (running.current || !eligible) return;
    running.current = true;
    setBusy(target ? "Uploading…" : "Submitting…");
    setFormError("");
    setNotice(null);
    let dispute = target;
    let refresh = true;

    try {
      if (!dispute) dispute = await submitBookingDispute(bookingId, description);
      if (files.length) {
        setBusy("Uploading…");
        await uploadBookingDisputeImages(bookingId, dispute.dispute_id, files);
      }
      setPendingUpload(null);
      setNotice({ message: target ? "Supporting images uploaded." : files.length ? "Dispute submitted with supporting images." : "Dispute submitted." });
      setEditor(null);
    } catch (error) {
      if (error.status === 401 || error.status === 403 || (!dispute && error.status === 404)) {
        setEditor(null);
        onAccessDenied(error);
        refresh = false;
      } else if (dispute) {
        setPendingUpload({ disputeId: dispute.dispute_id, attachmentCount: dispute.attachments.length, files });
        const message = typeof error.detail === "string" ? error.detail : "The image upload could not be confirmed.";
        setNotice({ error: true, message: `${target ? "" : "Your dispute was submitted. "}${message} Check the dispute’s images before retrying.` });
        setEditor(null);
      } else if (!error.status || error.status === 409 || error.status >= 500) {
        setNotice({ error: true, message: error.status === 409 && typeof error.detail === "string" ? error.detail
          : "Could not confirm whether your dispute was submitted. Check the refreshed dispute list before trying again." });
        setEditor(null);
      } else {
        setFormError(error.message || "Could not submit the dispute. Check your description and try again.");
        refresh = false;
      }
    } finally {
      if (refresh) onUpdated();
      running.current = false;
      setBusy(null);
    }
  }

  function renderEvidenceAction(dispute) {
    if (!isOpenBookingDispute(dispute)) return null;
    const capacity = MAX_BOOKING_IMAGES - dispute.attachments.length;
    if (capacity <= 0) return <p>The dispute has reached the five-image limit.</p>;
    const canRetry = current && canRetryDisputeImages(dispute, pendingUpload, capacity);

    return <button type="button" className="booking-management__button" disabled={!canAdd(dispute) || Boolean(busy)}
      onClick={(event) => openEditor(event.currentTarget, dispute, canRetry ? pendingUpload.files : [])}>
      {canRetry ? "Retry image upload" : "Add supporting images"}
    </button>;
  }

  return (
    <div className="customer-booking-disputes">
      <BookingActionNotice notice={notice} />
      <BookingDisputes request={request} className="booking-details-card" renderActions={renderEvidenceAction}
        onRefresh={onRefresh} actions={canReport && <button type="button" className="booking-management__button booking-management__action"
          disabled={Boolean(busy)} onClick={(event) => openEditor(event.currentTarget)}>Report a Problem</button>} />
      {editor && <DisputeEditor editor={editor} target={target} eligible={eligible} busy={busy} error={formError}
        onClose={() => { if (!running.current) setEditor(null); }} onSubmit={save} returnFocusRef={returnFocusRef} />}
    </div>
  );
}
