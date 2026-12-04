import assert from "node:assert/strict";
import test from "node:test";
import { prepareBookingDraft } from "../src/utils/bookingDraft.js";

const services = [{ service_id: "first" }, { service_id: "second" }];
const appointment = "2027-01-10T10:15";

test("prepares one booking item and problem description per selected provider service", () => {
  const { errors, draft } = prepareBookingDraft({
    appointment,
    address: "  Service address  ",
    descriptions: { first: "  Repair the tap  ", second: "Inspect the drain", elsewhere: "Other provider" },
    services,
  });

  assert.deepEqual(errors, {});
  assert.deepEqual(draft, {
    appointment_at: new Date(appointment).toISOString(),
    service_address: "Service address",
    services: [
      { service_id: "first", problem_description: "Repair the tap" },
      { service_id: "second", problem_description: "Inspect the drain" },
    ],
  });
});

test("requires a valid appointment, address, and at least one available service", () => {
  const { errors, draft } = prepareBookingDraft({
    appointment: "invalid",
    address: " ",
    descriptions: { elsewhere: "Other provider" },
    services,
  });

  assert.equal(draft, null);
  assert.deepEqual(Object.keys(errors).sort(), ["address", "appointment", "services"]);
});

test("requires a separate nonblank problem description for each selected service", () => {
  const { errors, draft } = prepareBookingDraft({
    appointment,
    address: "Service address",
    descriptions: { first: "Repair the tap", second: " " },
    services,
  });

  assert.equal(draft, null);
  assert.deepEqual(Object.keys(errors), ["second"]);
});
