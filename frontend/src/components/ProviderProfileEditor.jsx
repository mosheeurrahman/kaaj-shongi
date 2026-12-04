import { useEffect, useId, useRef, useState } from "react";
import { useAuth } from "../auth/useAuth.js";
import { apiRequest } from "../services/api.js";
import { formRequestErrors } from "../utils/formRequestErrors.js";

const fields = [
  { name: "name", label: "Name", maxLength: 100, autoComplete: "name" },
  { name: "phone_no", label: "Phone number (optional)", maxLength: 25, type: "tel", autoComplete: "tel" },
  { name: "address", label: "Address (optional)", autoComplete: "street-address" },
  { name: "bio", label: "Bio (optional)", multiline: true },
];

function profileFields(profile) {
  return Object.fromEntries(fields.map(({ name }) => [name, profile[name] ?? ""]));
}

export default function ProviderProfileEditor({ visible, providerId, onSaved }) {
  const { authenticatedRequest } = useAuth();
  const id = useId();
  const heading = useRef(null);
  const form = useRef(null);
  const submission = useRef(false);
  const [profile, setProfile] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const [loadError, setLoadError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [feedback, setFeedback] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (visible) heading.current?.focus();
  }, [visible]);

  useEffect(() => {
    const controller = new AbortController();
    async function loadProfile() {
      try {
        const data = await apiRequest(`/api/marketplace/providers/${encodeURIComponent(providerId)}`, {
          signal: controller.signal,
          cache: "no-store",
        });
        if (data?.id !== providerId || typeof data.name !== "string") {
          throw new Error("Invalid provider profile response.");
        }
        if (!controller.signal.aborted) setProfile(profileFields(data));
      } catch (error) {
        if (!controller.signal.aborted) setLoadError(formRequestErrors(error).message);
      }
    }
    void loadProfile();
    return () => controller.abort();
  }, [providerId, attempt]);

  useEffect(() => {
    form.current?.querySelector('[aria-invalid="true"]')?.focus();
  }, [fieldErrors]);

  async function save(event) {
    event.preventDefault();
    if (submission.current) return;

    const body = {
      name: profile.name.trim(),
      phone_no: profile.phone_no.trim() || null,
      address: profile.address.trim() || null,
      bio: profile.bio.trim() || null,
    };
    const errors = {};
    if (!body.name) errors.name = "Enter your name.";
    if ([...body.name].length > 100) errors.name = "Use 100 characters or fewer.";
    if (body.phone_no && [...body.phone_no].length > 25) errors.phone_no = "Use 25 characters or fewer.";
    setFieldErrors(errors);
    setFeedback(null);
    if (Object.keys(errors).length) {
      setFeedback({ message: "Check the highlighted fields and try again.", error: true });
      return;
    }

    submission.current = true;
    setSaving(true);
    try {
      const updated = await authenticatedRequest("/api/providers/me", { method: "PATCH", body });
      setProfile(profileFields(updated));
      onSaved(updated.name);
      setFeedback({ message: "Profile saved.", error: false });
    } catch (error) {
      const { fieldErrors: errorsFromApi, message } = formRequestErrors(error, fields.map(({ name }) => name));
      setFieldErrors(errorsFromApi);
      setFeedback({ message, error: true });
    } finally {
      submission.current = false;
      setSaving(false);
    }
  }

  return (
    <section className="account-panel" aria-labelledby={`${id}-title`} hidden={!visible}>
      <h2 id={`${id}-title`} ref={heading} tabIndex={-1}>My Profile</h2>
      {!profile && !loadError && <p role="status">Loading your profile…</p>}
      {loadError && (
        <>
          <p className="account-error" role="alert">{loadError}</p>
          <button className="refresh-button" type="button" onClick={() => {
            setLoadError("");
            setAttempt((previous) => previous + 1);
          }}>
            Retry profile
          </button>
        </>
      )}
      {profile && (
        <form ref={form} onSubmit={save} noValidate>
          <div className="account-fields">
            {fields.map(({ name, label, multiline, ...props }) => {
              const fieldId = `${id}-${name}`;
              const error = fieldErrors[name];
              const Control = multiline ? "textarea" : "input";
              return (
                <div className="account-field" key={name}>
                  <label htmlFor={fieldId}>{label}</label>
                  <Control
                    id={fieldId}
                    name={name}
                    value={profile[name]}
                    onChange={(event) => {
                      const value = event.target.value;
                      setProfile((current) => ({ ...current, [name]: value }));
                    }}
                    required={name === "name"}
                    disabled={saving}
                    aria-invalid={error ? true : undefined}
                    aria-describedby={error ? `${fieldId}-error` : undefined}
                    {...props}
                  />
                  {error && <p id={`${fieldId}-error`} className="account-error">{error}</p>}
                </div>
              );
            })}
          </div>
          {feedback && <p role={feedback.error ? "alert" : "status"}>{feedback.message}</p>}
          <div className="account-actions">
            <button className="refresh-button service-search-button" type="submit" disabled={saving}>
              {saving ? "Saving…" : "Save profile"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
