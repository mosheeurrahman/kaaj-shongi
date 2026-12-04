import { useEffect, useId, useRef, useState } from "react";
import { formRequestErrors } from "../utils/formRequestErrors.js";
import { readAccountForm } from "./accountForm.js";
import { useAuth } from "./useAuth.js";

export default function AuthForm({ mode, role, onRoleChange, onSwitchMode, onSuccess, onClose }) {
  const { login, signup } = useAuth();
  const id = useId();
  const heading = useRef(null);
  const form = useRef(null);
  const submission = useRef(false);
  const [submitting, setSubmitting] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({});
  const [message, setMessage] = useState("");
  const isSignup = mode === "signup";
  const passwordType = showPassword ? "text" : "password";

  useEffect(() => {
    heading.current?.focus();
  }, []);

  useEffect(() => {
    form.current?.querySelector('[aria-invalid="true"]')?.focus();
  }, [fieldErrors]);

  function changeRole(event) {
    setFieldErrors({});
    setMessage("");
    onRoleChange(event.target.value);
  }

  async function submit(event) {
    event.preventDefault();
    if (submission.current) return;

    const submittedForm = event.currentTarget;
    const { fields, errors } = readAccountForm(submittedForm, mode, role);
    setFieldErrors(errors);
    setMessage("");
    if (Object.keys(errors).length) {
      setMessage("Check the highlighted fields and try again.");
      return;
    }

    submission.current = true;
    setSubmitting(true);
    try {
      const authenticate = isSignup ? signup : login;
      const user = await authenticate(role, fields);
      submittedForm.reset();
      onSuccess(user, isSignup ? fields.name : null);
    } catch (error) {
      const availableFields = Array.from(submittedForm.elements, (element) => element.name);
      const { fieldErrors: errorsFromApi, message: apiMessage } = formRequestErrors(error, availableFields);
      setFieldErrors(errorsFromApi);
      setMessage(apiMessage);
    } finally {
      submission.current = false;
      setSubmitting(false);
    }
  }

  function field(name, label, props = {}) {
    const inputId = `${id}-${name}`;
    const errorId = `${inputId}-error`;
    const error = fieldErrors[name];
    const Control = name === "bio" ? "textarea" : "input";
    return (
      <div className="account-field">
        <label htmlFor={inputId}>{label}</label>
        <Control
          id={inputId}
          name={name}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          {...props}
        />
        {error && <p id={errorId} className="account-error">{error}</p>}
      </div>
    );
  }

  return (
    <section className="account-panel" aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`} ref={heading} tabIndex={-1}>
        {isSignup ? "Sign up" : "Log in"}
      </h2>

      <form ref={form} onSubmit={submit} noValidate>
        <fieldset className="account-type" disabled={submitting}>
          <legend>Account type</legend>
          <label>
            <input type="radio" name="role" value="customer" checked={role === "customer"} onChange={changeRole} />
            Customer
          </label>
          <label>
            <input type="radio" name="role" value="provider" checked={role === "provider"} onChange={changeRole} />
            Provider
          </label>
        </fieldset>

        <div className="account-fields">
          {isSignup && field("name", "Name", { autoComplete: "name", required: true, disabled: submitting })}
          {field("email", "Email", { type: "email", autoComplete: "email", required: true, disabled: submitting })}
          {field("password", "Password", {
            type: passwordType,
            autoComplete: isSignup ? "new-password" : "current-password",
            minLength: isSignup ? 8 : undefined,
            required: true,
            disabled: submitting,
          })}
          {isSignup && field("confirm_password", "Confirm password", {
            type: passwordType, autoComplete: "new-password", required: true, disabled: submitting,
          })}
          <button
            className="service-link account-password-button"
            type="button"
            aria-controls={isSignup ? `${id}-password ${id}-confirm_password` : `${id}-password`}
            disabled={submitting}
            onClick={() => setShowPassword((previous) => !previous)}
          >
            {showPassword ? "Hide" : "Show"} {isSignup ? "passwords" : "password"}
          </button>
          {isSignup && (
            <>
              {field("phone_no", "Phone number (optional)", { type: "tel", autoComplete: "tel", disabled: submitting })}
              {field("address", "Address (optional)", { autoComplete: "street-address", disabled: submitting })}
              {role === "provider" && field("bio", "Bio (optional)", { rows: 3, disabled: submitting })}
            </>
          )}
        </div>

        {message && <p className="account-error" role="alert">{message}</p>}
        {submitting && <p role="status">{isSignup ? "Creating account…" : "Logging in…"}</p>}

        <div className="account-actions">
          <button className="refresh-button service-search-button" type="submit" disabled={submitting}>
            {isSignup ? "Sign up" : "Log in"}
          </button>
          <button className="refresh-button" type="button" onClick={onClose} disabled={submitting}>Cancel</button>
        </div>
      </form>

      <p className="account-switch">
        {isSignup ? "Already have an account?" : "Need an account?"}{" "}
        <button className="service-link" type="button" onClick={onSwitchMode} disabled={submitting}>
          {isSignup ? `Log in as a ${role}` : `Sign up as a ${role}`}
        </button>
      </p>
    </section>
  );
}
