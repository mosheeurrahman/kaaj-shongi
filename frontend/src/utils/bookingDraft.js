export function prepareBookingDraft({ appointment, address, descriptions, services }) {
  const errors = {};
  const date = new Date(appointment);
  const serviceAddress = address.trim();
  // The provider profile supplies the only service IDs eligible for this draft.
  const selected = services.filter(({ service_id }) => Object.hasOwn(descriptions, service_id));
  const items = selected.map(({ service_id }) => ({
    service_id,
    problem_description: descriptions[service_id].trim(),
  }));

  if (!appointment || Number.isNaN(date.getTime())) {
    errors.appointment = "Enter a valid appointment date and time.";
  }
  if (!serviceAddress) errors.address = "Enter the service address.";
  if (!items.length) errors.services = "Select at least one service.";
  for (const item of items) {
    if (!item.problem_description) errors[item.service_id] = "Describe the problem for this service.";
  }

  return {
    errors,
    draft: Object.keys(errors).length ? null : {
      appointment_at: date.toISOString(),
      service_address: serviceAddress,
      services: items,
    },
  };
}
