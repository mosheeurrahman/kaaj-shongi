import assert from "node:assert/strict";
import test from "node:test";
import { ApiError } from "../src/services/api.js";
import { getCustomerBooking, getCustomerBookings, updateCustomerBooking } from "../src/services/customerBookings.js";
import { canEditBooking, groupBookings, localAppointment, prepareBookingChanges } from "../src/utils/customerBookings.js";

const customer = { user_id: "owner", role: "customer" };
const detail = {
  booking: {
    booking_id: "fixture-booking", customer_id: "owner", provider_id: "provider",
    provider_name: "Fixture provider", appointment_at: "2027-01-15T08:12:43+00:00",
    service_address: "Original address", status: "pending",
  },
  services: [
    { service_id: "s1", service_name: "First service", agreed_price: 0.10, problem_description: "Original problem" },
    { service_id: "s2", service_name: "Second service", agreed_price: 4.75, problem_description: "Another problem" },
  ],
  subtotal: 4.85, platform_fee: 0.24, tax_amount: 0.49, total_amount: 5.58,
  status_history: [],
};

function originalValues() {
  return {
    appointment: localAppointment(detail.booking.appointment_at),
    address: detail.booking.service_address,
    descriptions: { s1: detail.services[0].problem_description, s2: detail.services[1].problem_description },
  };
}

test("loads a customer-scoped history without changing stored amounts", async () => {
  const signal = new AbortController().signal;
  const items = [{ ...detail.booking, total_amount: 5.58 }];
  const bookings = await getCustomerBookings((path, options) => {
    assert.equal(path, "/api/customers/me/bookings");
    assert.deepEqual(options, { cache: "no-store", signal });
    return { customer_id: "owner", bookings: items };
  }, "owner", signal);
  assert.equal(bookings, items);
  assert.equal(bookings[0].total_amount, 5.58);
});

test("history rejects a different customer and preserves API errors for retry", async () => {
  await assert.rejects(getCustomerBookings(() => ({ customer_id: "other", bookings: [] }), "owner"), /could not be read/);
  let calls = 0;
  const request = () => {
    if (++calls === 1) throw new ApiError("History is unavailable.", 503);
    return { customer_id: "owner", bookings: [] };
  };
  await assert.rejects(getCustomerBookings(request, "owner"), { status: 503 });
  assert.deepEqual(await getCustomerBookings(request, "owner"), []);
});

test("groups active statuses and closed statuses without inventing a completion status", () => {
  const rows = ["accepted", "declined", "pending", "cancelled"].map((status) => ({ status }));
  const grouped = groupBookings(rows);
  assert.deepEqual(grouped.current, [rows[0], rows[2]]);
  assert.deepEqual(grouped.past, [rows[1], rows[3]]);
});

test("loads matching owned detail and retains saved services and totals", async () => {
  const result = await getCustomerBooking((path, options) => {
    assert.equal(path, "/api/bookings/fixture-booking");
    assert.equal(options.cache, "no-store");
    return detail;
  }, "fixture-booking", "owner");
  assert.equal(result, detail);
  assert.equal(result.services[0].agreed_price, 0.10);
  assert.equal(result.total_amount, 5.58);
  await assert.rejects(getCustomerBooking(() => detail, "fixture-booking", "other"), /could not be read/);
});

test("only the owning customer can edit a pending booking", () => {
  assert.equal(canEditBooking(customer, detail.booking), true);
  assert.equal(canEditBooking({ ...customer, user_id: "other" }, detail.booking), false);
  assert.equal(canEditBooking({ ...customer, role: "provider" }, detail.booking), false);
  for (const status of ["accepted", "declined", "cancelled"]) {
    assert.equal(canEditBooking(customer, { ...detail.booking, status }), false);
  }
});

test("untouched fields produce no changes even when the original date includes seconds", () => {
  assert.deepEqual(prepareBookingChanges(detail, originalValues()), { errors: {}, changes: {} });
});

test("sends only changed address and service descriptions, without altering prices", async () => {
  const values = originalValues();
  values.address = "  Updated address  ";
  values.descriptions.s2 = "Updated problem";
  const { errors, changes } = prepareBookingChanges(detail, values);
  assert.deepEqual(errors, {});
  assert.deepEqual(changes, {
    service_address: "Updated address",
    problem_descriptions: [{ service_id: "s2", problem_description: "Updated problem" }],
  });
  const result = await updateCustomerBooking((path, options) => {
    assert.equal(path, "/api/bookings/fixture-booking");
    assert.equal(options.method, "PATCH");
    assert.deepEqual(options.body, changes);
    return { booking_id: "fixture-booking", message: "Booking updated successfully" };
  }, "fixture-booking", changes);
  assert.equal(result.message, "Booking updated successfully");
});

test("converts a changed local appointment to UTC and rejects cleared required fields", () => {
  const values = originalValues();
  values.appointment = "2027-01-20T09:30";
  assert.deepEqual(prepareBookingChanges(detail, values), {
    errors: {}, changes: { appointment_at: new Date(values.appointment).toISOString() },
  });
  values.appointment = "";
  values.address = " ";
  values.descriptions.s1 = "";
  assert.deepEqual(Object.keys(prepareBookingChanges(detail, values).errors).sort(), ["address", "appointment", "s1"]);
});
