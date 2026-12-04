export function groupBookings(bookings) {
  const current = [];
  const past = [];
  for (const booking of bookings) {
    if (booking.status === "declined" || booking.status === "cancelled") {
      past.push(booking);
    } else {
      current.push(booking);
    }
  }
  return { current, past };
}

export function canEditBooking(user, booking) {
  return user?.role === "customer" && booking?.status === "pending" && booking.customer_id === user.user_id;
}

export function localAppointment(value) {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return "";
  const pad = (part) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function prepareBookingChanges(detail, values) {
  const errors = {};
  const changes = {};
  const { booking, services } = detail;
  const address = values.address.trim();

  if (values.appointment !== localAppointment(booking.appointment_at)) {
    const date = new Date(values.appointment);
    if (!values.appointment || localAppointment(values.appointment) !== values.appointment ||
        Number.isNaN(date.getTime())) {
      errors.appointment = "Enter a valid appointment date and time.";
    } else {
      changes.appointment_at = date.toISOString();
    }
  }
  if (address !== booking.service_address.trim()) {
    if (!address) errors.address = "Enter the service address.";
    else changes.service_address = address;
  }

  const descriptions = [];
  for (const service of services) {
    const id = service.service_id;
    const original = service.problem_description ?? "";
    const description = (values.descriptions[id] ?? original).trim();
    if (description === original.trim()) continue;
    if (!description) errors[id] = "Describe the problem for this service.";
    else descriptions.push({ service_id: id, problem_description: description });
  }
  if (descriptions.length) changes.problem_descriptions = descriptions;
  return { errors, changes };
}
