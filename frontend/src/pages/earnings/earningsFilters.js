export const dateRanges = [
  ["7d", "Last 7 days"],
  ["30d", "Last 30 days"],
  ["90d", "Last 90 days"],
  ["all", "All time"],
  ["custom", "Custom range"],
];

export const earningsPeriods = [
  ["day", "Daily"],
  ["week", "Weekly"],
  ["month", "Monthly"],
];

const dhakaCalendar = new Intl.DateTimeFormat("en-BD", {
  timeZone: "Asia/Dhaka", year: "numeric", month: "2-digit", day: "2-digit",
});
const detailedDate = new Intl.DateTimeFormat("en-BD", { timeZone: "UTC", dateStyle: "medium" });
const chartDate = new Intl.DateTimeFormat("en-BD", { timeZone: "UTC", day: "numeric", month: "short" });
const chartMonth = new Intl.DateTimeFormat("en-BD", { timeZone: "UTC", month: "short", year: "numeric" });
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const dayMs = 86_400_000;

function dateKey(date) {
  return date.toISOString().slice(0, 10);
}

export function isEarningsDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith("0000")) return false;
  const date = new Date(value);
  return Number.isFinite(+date) && dateKey(date) === value;
}

export function isEarningsDateRange(start, end) {
  return isEarningsDate(start) && isEarningsDate(end) && start <= end;
}

export function readEarningsFilters(search, now = new Date()) {
  const requestedRange = search.get("range");
  const requestedStart = search.get("start_date") ?? "";
  const requestedEnd = search.get("end_date") ?? "";
  const custom = (requestedRange === "custom" || !requestedRange)
    && isEarningsDateRange(requestedStart, requestedEnd);
  let range = "30d";
  if (custom) range = "custom";
  else if (dateRanges.some(([value]) => value === requestedRange && value !== "custom")) range = requestedRange;

  let startDate = "";
  let endDate = "";
  if (range === "custom") {
    startDate = requestedStart;
    endDate = requestedEnd;
  } else if (range !== "all") {
    const fields = Object.fromEntries(dhakaCalendar.formatToParts(now).map(({ type, value }) => [type, value]));
    endDate = `${fields.year.padStart(4, "0")}-${fields.month}-${fields.day}`;
    const days = Number.parseInt(range, 10);
    startDate = dateKey(new Date(Date.parse(endDate) - (days - 1) * dayMs));
  }
  const requestedCategory = search.get("category_id") ?? "";
  const requestedPeriod = search.get("period");
  const requestedPage = Number(search.get("page"));
  return {
    range,
    startDate,
    endDate,
    categoryId: uuid.test(requestedCategory) ? requestedCategory.toLowerCase() : "",
    period: earningsPeriods.some(([period]) => period === requestedPeriod) ? requestedPeriod : "day",
    page: Number.isInteger(requestedPage) && requestedPage >= 1 && requestedPage <= 1_000_000 ? requestedPage : 1,
  };
}

export function formatEarningsDate(value, { tick = false, period } = {}) {
  if (period === "month") return chartMonth.format(new Date(value));
  const label = (tick ? chartDate : detailedDate).format(new Date(value));
  return period === "week" && !tick ? `Week of ${label}` : label;
}

function periodStart(value, period) {
  const date = new Date(value);
  if (period === "month") date.setUTCDate(1);
  if (period === "week") date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 6) % 7));
  return +date;
}

function shiftPeriod(timestamp, period, count) {
  if (period !== "month") return timestamp + dayMs * (period === "week" ? 7 : 1) * count;
  const date = new Date(timestamp);
  date.setUTCMonth(date.getUTCMonth() + count);
  return +date;
}

export function buildEarningsChartPoints(items, { startDate, endDate, period }) {
  if (!items.length) return [];
  const points = new Map(items.map((item) => [Date.parse(item.period_start), item]));
  const activity = [...points.keys()].sort((a, b) => a - b);
  const start = startDate ? periodStart(startDate, period) : activity[0];
  const end = endDate ? periodStart(endDate, period) : activity.at(-1);

  // Keep long reports responsive while preserving the endpoints of zero-earnings gaps.
  const buckets = new Set([start, end, ...activity]);
  if (shiftPeriod(start, period, 366) > end) {
    for (let bucket = start; bucket < end; bucket = shiftPeriod(bucket, period, 1)) buckets.add(bucket);
  } else {
    for (const timestamp of activity) {
      const before = shiftPeriod(timestamp, period, -1);
      const after = shiftPeriod(timestamp, period, 1);
      if (before >= start) buckets.add(before);
      if (after <= end) buckets.add(after);
    }
  }
  return [...buckets].sort((a, b) => a - b).map((timestamp) => ({
    ...(points.get(timestamp) ?? { gross_poisha: 0, net_poisha: 0, paid_completed_jobs: 0 }),
    timestamp,
  }));
}
