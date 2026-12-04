import { useEffect, useId, useRef, useState } from "react";
import { useAuth } from "../auth/useAuth.js";
import { updateCustomerBooking } from "../services/customerBookings.js";
import { canEditBooking, localAppointment, prepareBookingChanges } from "../utils/customerBookings.js";
import { formRequestErrors } from "../utils/formRequestErrors.js";

export default function PendingBookingEditor({ detail, saving, onSavingChange, onCancel, onSaved, onUnavailable }) {
  const { user, authenticatedRequest } = useAuth();
  const { booking, services } = detail;
  const id = useId();
  const heading = useRef(null);
  const form = useRef(null);
  const submission = useRef(null);
  const [values, setValues] = useState(() => ({
    appointment: localAppointment(booking.appointment_at),
    address: booking.service_address,
    descriptions: Object.fromEntries(services.map(({ service_id, problem_description }) => (
      [service_id, problem_description ?? ""]
    ))),
  }));
  const [errors, setErrors] = useState({});
  const [message, setMessage] = useState("");

  useEffect(() => {
    heading.current?.focus();
    return () => submission.current?.abort();
  }, []);

  useEffect(() => {
    form.current?.querySelector('[aria-invalid="true"]')?.focus();
  }, [errors]);

  async function submit(event) {
    event.preventDefault();
    if (submission.current || !canEditBooking(user, booking)) return;

    const prepared = prepareBookingChanges(detail, values);
    setErrors(prepared.errors);
    setMessage("");
    if (Object.keys(prepared.errors).length) {
      setMessage("Check the highlighted fields and try again.");
      return;
    }
    if (!Object.keys(prepared.changes).length) {
      setMessage("Change at least one field before saving.");
      return;
    }

    const controller = new AbortController();
    submission.current = controller;
    onSavingChange(true);
    try {
      const updated = await updateCustomerBooking(
        authenticatedRequest, booking.booking_id, prepared.changes, controller.signal,
      );
      if (!controller.signal.aborted) onSaved(updated.message);
    } catch (error) {
      if (controller.signal.aborted) return;
      const { message } = formRequestErrors(error);
      if (error?.detail === "Only pending bookings can be edited" || [403, 404].includes(error?.status)) {
        onUnavailable(message);
      } else {
        setMessage(message);
      }
    } finally {
      submission.current = null;
      if (!controller.signal.aborted) onSavingChange(false);
    }
  }

  function field(name, label, Control, props) {
    const fieldId = `${id}-${name}`;
    return (
      <div className="account-field">
        <label htmlFor={fieldId}>{label}</label>
        <Control
          id={fieldId}
          aria-invalid={errors[name] ? true : undefined}
          aria-describedby={errors[name] ? `${fieldId}-error` : undefined}
          {...props}
        />
        {errors[name] && <p className="account-error" id={`${fieldId}-error`}>{errors[name]}</p>}
      </div>
    );
  }

  return (
    <section className="booking-editor" aria-labelledby={`${id}-heading`}>
      <h4 id={`${id}-heading`} ref={heading} tabIndex={-1}>Edit pending booking</h4>
      <form ref={form} onSubmit={submit} noValidate>
        <fieldset className="account-fields booking-edit-fields" disabled={saving}>
          {field("appointment", "Appointment date and time", "input", {
            type: "datetime-local",
            value: values.appointment,
            onChange: (event) => setValues({ ...values, appointment: event.target.value }),
          })}
          <p>Times use your device’s time zone.</p>
          {field("address", "Service address", "textarea", {
            rows: 2, value: values.address,
            onChange: (event) => setValues({ ...values, address: event.target.value }),
          })}
          {services.map(({ service_id, service_name }) => (
            <div key={service_id}>
              {field(service_id, `Problem description for ${service_name}`, "textarea", {
                rows: 3,
                value: values.descriptions[service_id],
                onChange: (event) => setValues({
                  ...values,
                  descriptions: { ...values.descriptions, [service_id]: event.target.value },
                }),
              })}
            </div>
          ))}
        </fieldset>
        {message && <p className="account-error" role="alert">{message}</p>}
        {saving && <p role="status">Saving booking changes…</p>}
        <div className="account-actions">
          <button className="refresh-button service-search-button" type="submit" disabled={saving}>Save changes</button>
          <button className="refresh-button" type="button" onClick={onCancel} disabled={saving}>Cancel editing</button>
        </div>
      </form>
    </section>
  );
}
