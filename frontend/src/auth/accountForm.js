export function readAccountForm(form, mode, role) {
  const values = new FormData(form);
  const text = (field) => String(values.get(field) ?? "");
  const email = text("email").trim();
  const password = text("password");
  const fields = { email, password };
  const errors = {};

  if (!email || form.elements.email.validity.typeMismatch) {
    errors.email = "Enter a valid email address.";
  }

  const passwordLength = [...password].length;
  if (!password) {
    errors.password = "Enter your password.";
  } else if ((mode === "signup" && passwordLength < 8) || passwordLength > 128) {
    errors.password = mode === "signup"
      ? "Use between 8 and 128 characters."
      : "Use 128 characters or fewer.";
  }

  if (mode === "signup") {
    const name = text("name").trim();
    const confirmation = text("confirm_password");
    const phone = text("phone_no").trim();
    const address = text("address").trim();
    const bio = text("bio").trim();

    if (!name) errors.name = "Enter your name.";
    if ([...name].length > 100) errors.name = "Use 100 characters or fewer.";
    if ([...phone].length > 25) errors.phone_no = "Use 25 characters or fewer.";
    if (!confirmation) {
      errors.confirm_password = "Confirm your password.";
    } else if (password !== confirmation) {
      errors.confirm_password = "Passwords must match.";
    }

    fields.name = name;
    if (phone) fields.phone_no = phone;
    if (address) fields.address = address;
    if (role === "provider" && bio) fields.bio = bio;
  }

  return { fields, errors };
}

