import { useEffect, useId, useRef, useState } from "react";
import { useAuth } from "../auth/useAuth.js";
import { apiRequest } from "../services/api.js";
import { getDriveFolderUrl } from "../utils/driveFolderUrl.js";
import { formRequestErrors } from "../utils/formRequestErrors.js";

export default function PortfolioEditor({ service, visible, disabled }) {
  const { authenticatedRequest } = useAuth();
  const id = useId();
  const mutation = useRef(false);
  const [folder, setFolder] = useState(undefined);
  const [draft, setDraft] = useState("");
  const [readStatus, setReadStatus] = useState("idle");
  const [readError, setReadError] = useState("");
  const [feedback, setFeedback] = useState(null);
  const [fieldError, setFieldError] = useState("");
  const [revision, setRevision] = useState(0);
  const [saving, setSaving] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const path = `/api/services/${encodeURIComponent(service.service_id)}/portfolio`;
  const active = service.active;
  const safeLink = folder ? getDriveFolderUrl(folder) : null;
  const unknownInactive = !active && folder === undefined;
  const canChange = active ? readStatus === "loaded" : Boolean(folder) || unknownInactive;
  const replacing = Boolean(folder) || unknownInactive;

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();

    async function loadPortfolio() {
      setReadStatus("loading");
      setReadError("");
      try {
        const data = await apiRequest(path, { signal: controller.signal, cache: "no-store" });
        if (!controller.signal.aborted) {
          setFolder(data.folder_url);
          setDraft(data.folder_url);
          setReadStatus("loaded");
        }
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error?.status === 404) {
          setFolder(null);
          setDraft("");
          setReadStatus("loaded");
        } else {
          setReadError(formRequestErrors(error).message);
          setReadStatus("error");
        }
      }
    }

    void loadPortfolio();
    return () => controller.abort();
  }, [active, path, revision]);

  async function updatePortfolio(method, url) {
    if (mutation.current || disabled || !canChange) return;
    mutation.current = true;
    setSaving(true);
    setFeedback(null);
    setFieldError("");
    try {
      const options = method === "DELETE" ? { method } : { method, body: { folder_url: url } };
      const data = await authenticatedRequest(path, options);
      const savedFolder = method === "DELETE" ? null : data.folder_url;
      setFolder(savedFolder);
      setDraft(savedFolder ?? "");
      setReadStatus("loaded");
      setConfirming(false);
      const message = { POST: "Portfolio link added.", PUT: "Portfolio link updated.", DELETE: "Portfolio link removed." };
      setFeedback({ error: false, message: message[method] });
      if (active) setRevision((previous) => previous + 1);
    } catch (error) {
      const { fieldErrors, message } = formRequestErrors(error, ["folder_url"]);
      setFieldError(fieldErrors.folder_url ?? "");
      setFeedback({ error: true, message });
      if (active && (error?.status === 404 || error?.status === 409)) {
        setConfirming(false);
        setReadStatus("loading");
        setRevision((previous) => previous + 1);
      }
    } finally {
      mutation.current = false;
      setSaving(false);
    }
  }

  function save(event) {
    event.preventDefault();
    if (mutation.current || !canChange || confirming) return;
    const url = getDriveFolderUrl(draft.trim());
    if (!url) {
      setFeedback(null);
      setFieldError("Enter a valid Google Drive folder URL.");
      return;
    }
    void updatePortfolio(replacing ? "PUT" : "POST", url);
  }

  return (
    <section className="portfolio-editor" aria-labelledby={`${id}-title`} hidden={!visible}>
      <h4 id={`${id}-title`}>Portfolio</h4>
      {active && (readStatus === "loading" || readStatus === "idle") && <p role="status">Loading portfolio…</p>}
      {active && readError && (
        <>
          <p className="account-error" role="alert">{readError}</p>
          <button className="refresh-button" type="button" onClick={() => setRevision((previous) => previous + 1)}>
            Retry portfolio
          </button>
        </>
      )}

      {safeLink && (
        <p>Saved folder{" "}
          <a className="service-link" href={safeLink} target="_blank" rel="noopener noreferrer">
            {safeLink}
          </a>
        </p>
      )}
      {folder && !safeLink && <p>The saved folder URL is invalid. Replace it with a Google Drive folder URL.</p>}
      {folder === null && (!active || readStatus === "loaded") && <p>No portfolio folder is saved.</p>}
      {!active && <p>Reactivate this service before adding a new portfolio link.</p>}
      {unknownInactive && <p>The saved link is unavailable while this service is inactive. You can replace or remove an existing link.</p>}
      {feedback && <p role={feedback.error ? "alert" : "status"}>{feedback.message}</p>}

      {canChange && (
        <form onSubmit={save} noValidate>
          <div className="account-field">
            <label htmlFor={`${id}-folder`}>Google Drive folder URL</label>
            <input
              id={`${id}-folder`}
              type="url"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              aria-invalid={fieldError ? true : undefined}
              aria-describedby={fieldError ? `${id}-error` : undefined}
              disabled={disabled || saving || confirming}
              required
            />
            {fieldError && <p className="account-error" id={`${id}-error`}>{fieldError}</p>}
          </div>
          <div className="account-actions">
            {confirming ? (
              <>
                <p>This removes the portfolio link and leaves the Google Drive folder unchanged.</p>
                <button className="refresh-button" type="button" disabled={disabled || saving}
                  onClick={() => updatePortfolio("DELETE")}
                >
                  Confirm removal
                </button>
                <button className="refresh-button" type="button" disabled={saving} onClick={() => setConfirming(false)}>
                  Cancel
                </button>
              </>
            ) : (
              <>
                <button className="refresh-button service-search-button" type="submit" disabled={disabled || saving}>
                  {saving ? "Saving…" : replacing ? "Replace link" : "Add link"}
                </button>
                {replacing && (
                  <button className="refresh-button" type="button" disabled={disabled || saving} onClick={() => setConfirming(true)}>
                    Remove link
                  </button>
                )}
              </>
            )}
          </div>
        </form>
      )}
    </section>
  );
}
