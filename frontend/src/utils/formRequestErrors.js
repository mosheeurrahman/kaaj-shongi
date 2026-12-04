export function formRequestErrors(error, fields = []) {
  if (error instanceof TypeError) {
    return { fieldErrors: {}, message: "Couldn’t reach KaajShongi. Check your connection and try again." };
  }
  if (!Array.isArray(error?.detail)) {
    return { fieldErrors: {}, message: error?.message || "Couldn’t complete the request. Try again." };
  }

  const fieldErrors = {};
  const messages = [];
  for (const entry of error.detail) {
    const field = entry.loc?.at(-1);
    if (fields.includes(field)) {
      fieldErrors[field] = entry.msg;
    } else if (entry.msg) {
      messages.push(entry.msg);
    }
  }
  return {
    fieldErrors,
    message: messages.join(" ") || "Check the highlighted fields and try again.",
  };
}
