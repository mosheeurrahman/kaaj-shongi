import assert from "node:assert/strict";
import test from "node:test";
import { bookingDateRange, estimateReschedule, nextScheduleRefresh } from "../src/utils/bookingSchedule.js";

test("Friday in Dhaka starts at 18:00 UTC and keeps the 30-day window", () => {
  const midnight = new Date("2026-12-24T18:00:00Z");
  assert.deepEqual(bookingDateRange(midnight), { first: "2026-12-25", last: "2027-01-24" });
  assert.equal(nextScheduleRefresh("2026-12-24", [], midnight), null);
  assert.equal(nextScheduleRefresh("2026-12-26", [], midnight), 86400100);
});

test("refresh after the next slot starts, including manually blocked slots", () => {
  const slots = [{ start_time: "09:00", is_elapsed: true }, { start_time: "12:00", status: "blocked" }];
  assert.equal(nextScheduleRefresh("2026-12-25", slots, new Date("2026-12-25T05:59:59Z")), 1100);
});

test("additional slots multiply both service charges and keep one platform fee", () => {
  const services = [{ agreed_price: "100" }, { agreed_price: "200" }];
  assert.deepEqual(estimateReschedule(services, { platform_fee: "15", tax_amount: "30" }, 1, 2), {
    subtotal: "600.00", platform_fee: "15.00", tax_amount: "60.00", final_total: "675.00",
  });
});
