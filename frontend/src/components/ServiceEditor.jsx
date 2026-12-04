import { useEffect, useId, useRef, useState } from "react";
import { formRequestErrors } from "../utils/formRequestErrors.js";

const FIELDS = ["category_id", "service_name", "description", "price", "included_details", "excluded_details"];

export default function ServiceEditor({ service, categories, saving, onSave, onCancel }) {
  const id = useId();
  const heading = useRef(null);
  const form = useRef(null);
  const [categoryId, setCategoryId] = useState(service?.category_id ?? "");
  const [fieldErrors, setFieldErrors] = useState({});
  const [message, setMessage] = useState("");
  const existingCategoryUnavailable = service && !categories.some(({ id }) => id === service.category_id);

  useEffect(() => {
    heading.current?.focus();
  }, []);

  useEffect(() => {
    form.current?.querySelector('[aria-invalid="true"]')?.focus();
  }, [fieldErrors]);

  async function submit(event) {
    event.preventDefault();
    if (saving) return;

    const values = new FormData(event.currentTarget);
    const read = (name) => String(values.get(name) ?? "").trim();
    const name = read("service_name");
    const price = read("price");
    const errors = {};

    if (!categoryId) errors.category_id = "Select a category.";
    if (!name) errors.service_name = "Enter a service name.";
    if ([...name].length > 150) errors.service_name = "Use 150 characters or fewer.";
    if (!price) {
      errors.price = "Enter a price.";
    } else if (!/^(?:\d+(?:\.\d{1,2})?|\.\d{1,2})$/.test(price) ||
               Number(price) <= 0 || Number(price) > 99999999.99) {
      errors.price = "Enter a price greater than zero, up to 99,999,999.99, with at most two decimal places.";
    }

    setFieldErrors(errors);
    setMessage("");
    if (Object.keys(errors).length) {
      setMessage("Check the highlighted fields and try again.");
      return;
    }

    const body = {
      service_name: name,
      description: read("description") || null,
      price,
      included_details: read("included_details") || null,
      excluded_details: read("excluded_details") || null,
    };
    if (categoryId !== service?.category_id) body.category_id = categoryId;

    try {
      await onSave(body);
    } catch (error) {
      const { fieldErrors: errorsFromApi, message: apiMessage } = formRequestErrors(error, FIELDS);
      setFieldErrors(errorsFromApi);
      setMessage(apiMessage);
    }
  }

  function field(name, label, Control, props) {
    const fieldId = `${id}-${name}`;
    const error = fieldErrors[name];
    return (
      <div className="account-field">
        <label htmlFor={fieldId}>{label}</label>
        <Control
          id={fieldId}
          name={name}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${fieldId}-error` : undefined}
          disabled={saving}
          {...props}
        />
        {error && <p className="account-error" id={`${fieldId}-error`}>{error}</p>}
      </div>
    );
  }

  return (
    <section className="provider-service-editor" aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`} ref={heading} tabIndex={-1}>{service ? "Edit service" : "Add a service"}</h3>
      <form ref={form} onSubmit={submit} noValidate>
        <div className="account-fields">
          <div className="account-field">
            <label htmlFor={`${id}-category`}>Category</label>
            <select
              id={`${id}-category`}
              name="category_id"
              value={categoryId}
              onChange={(event) => setCategoryId(event.target.value)}
              required
              disabled={saving}
              aria-invalid={fieldErrors.category_id ? true : undefined}
              aria-describedby={fieldErrors.category_id ? `${id}-category-error` : undefined}
            >
              <option value="">Select a category</option>
              {existingCategoryUnavailable && <option value={service.category_id}>Current category (unavailable)</option>}
              {categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
            </select>
            {fieldErrors.category_id && <p className="account-error" id={`${id}-category-error`}>{fieldErrors.category_id}</p>}
          </div>
          {field("service_name", "Service name", "input", { defaultValue: service?.service_name, required: true, maxLength: 150 })}
          {field("description", "Description (optional)", "textarea", { defaultValue: service?.description ?? "", rows: 3 })}
          {field("price", "Price", "input", { type: "number", min: "0.01", step: "0.01", defaultValue: service?.price, required: true })}
          {field("included_details", "Included details (optional)", "textarea", { defaultValue: service?.included_details ?? "", rows: 2 })}
          {field("excluded_details", "Excluded details (optional)", "textarea", { defaultValue: service?.excluded_details ?? "", rows: 2 })}
        </div>
        {message && <p className="account-error" role="alert">{message}</p>}
        <div className="account-actions">
          <button className="refresh-button service-search-button" type="submit" disabled={saving}>
            {saving ? "Saving…" : service ? "Save changes" : "Create service"}
          </button>
          <button className="refresh-button" type="button" onClick={onCancel} disabled={saving}>Cancel</button>
        </div>
      </form>
    </section>
  );
}
