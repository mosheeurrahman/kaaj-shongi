import assert from "node:assert/strict";
import test from "node:test";
import {
  buildEarningsChartPoints, isEarningsDateRange, readEarningsFilters,
} from "../src/pages/earnings/earningsFilters.js";

const atDhakaMidnight = new Date("2025-01-10T18:00:00Z");
const formatDay = (timestamp) => new Date(timestamp).toISOString().slice(0, 10);
const categoryId = "00000000-0000-4000-8000-000000000001";

test("earnings presets include today and roll over at midnight in Dhaka", () => {
  const before = readEarningsFilters(new URLSearchParams(), new Date(+atDhakaMidnight - 1));
  assert.equal(before.endDate, "2025-01-10");
  const current = readEarningsFilters(new URLSearchParams(), atDhakaMidnight);
  assert.deepEqual(current, {
    range: "30d", startDate: "2024-12-13", endDate: "2025-01-11", categoryId: "", period: "day", page: 1,
  });
  assert.equal(readEarningsFilters(new URLSearchParams("range=7d"), atDhakaMidnight).startDate, "2025-01-05");
});

test("earnings filters preserve valid custom dates, category, chart period and history page", () => {
  const query = new URLSearchParams({
    range: "custom", start_date: "2024-02-29", end_date: "2024-02-29", category_id: categoryId,
    period: "week", page: "2",
  });
  assert.deepEqual(readEarningsFilters(query, atDhakaMidnight), {
    range: "custom", startDate: "2024-02-29", endDate: "2024-02-29", categoryId, period: "week", page: 2,
  });
});

test("invalid earnings URL parameters fall back without sending an invalid query", () => {
  assert.equal(isEarningsDateRange("2025-02-29", "2025-03-01"), false);
  assert.equal(isEarningsDateRange("2025-01-12", "2025-01-11"), false);
  const query = new URLSearchParams("range=custom&start_date=2025-02-30&end_date=2025-03-01&category_id=x&period=year&page=-1");
  assert.deepEqual(readEarningsFilters(query, atDhakaMidnight), readEarningsFilters(new URLSearchParams(), atDhakaMidnight));
  const allTime = readEarningsFilters(new URLSearchParams("range=all"), atDhakaMidnight);
  assert.equal(allTime.startDate, "");
  assert.equal(allTime.endDate, "");
});

test("earnings chart preserves a fully refunded period and includes days with zero activity", () => {
  const points = buildEarningsChartPoints([
    { period_start: "2025-01-02", gross_poisha: 10002, net_poisha: 0, paid_completed_jobs: 1 },
  ], { startDate: "2025-01-01", endDate: "2025-01-03", period: "day" });
  assert.deepEqual(points.map(({ timestamp, gross_poisha, net_poisha, paid_completed_jobs }) =>
    [formatDay(timestamp), gross_poisha, net_poisha, paid_completed_jobs]), [
    ["2025-01-01", 0, 0, 0],
    ["2025-01-02", 10002, 0, 1],
    ["2025-01-03", 0, 0, 0],
  ]);
});

test("weekly and monthly chart gaps align with backend calendar periods", () => {
  const onePoint = (period_start) => [{ period_start, gross_poisha: 100, net_poisha: 100, paid_completed_jobs: 1 }];
  const weeks = buildEarningsChartPoints(onePoint("2024-12-30"), { startDate: "2024-12-31", endDate: "2025-01-15", period: "week" });
  const months = buildEarningsChartPoints(onePoint("2025-01-01"), { startDate: "2025-01-16", endDate: "2025-03-15", period: "month" });
  assert.deepEqual(weeks.map(({ timestamp }) => formatDay(timestamp)), ["2024-12-30", "2025-01-06", "2025-01-13"]);
  assert.deepEqual(months.map(({ timestamp }) => formatDay(timestamp)), ["2025-01-01", "2025-02-01", "2025-03-01"]);
});

test("a long report keeps dated zero points on both ends of a multi-year gap", () => {
  const points = buildEarningsChartPoints([
    { period_start: "2019-01-01", gross_poisha: 100, net_poisha: 100, paid_completed_jobs: 1 },
    { period_start: "2025-01-01", gross_poisha: 200, net_poisha: 200, paid_completed_jobs: 1 },
  ], { period: "day" });
  assert.deepEqual(points.map(({ timestamp, net_poisha }) => [formatDay(timestamp), net_poisha]), [
    ["2019-01-01", 100], ["2019-01-02", 0], ["2024-12-31", 0], ["2025-01-01", 200],
  ]);
});
