const dhakaZone = "Asia/Dhaka";
const calendarKeys = new Intl.DateTimeFormat("en-CA", {
  timeZone: dhakaZone, year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
const calendarLabel = new Intl.DateTimeFormat("en-BD", {
  timeZone: "UTC", year: "numeric", month: "long", day: "numeric",
});
const slotTimes = {
  1: ["09:00", "11:00"],
  2: ["12:00", "14:00"],
  3: ["15:00", "17:00"],
  4: ["18:00", "20:00"],
};

export function isCalendarDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || "")) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

function dhakaClock(now = new Date()) {
  const { year, month, day, hour, minute } = Object.fromEntries(
    calendarKeys.formatToParts(now).map(({ type, value }) => [type, value]),
  );
  return { date: `${year}-${month}-${day}`, time: `${hour}:${minute}` };
}

export function bookingDateRange(now) {
  const { date } = dhakaClock(now);
  const last = new Date(`${date}T00:00:00Z`);
  last.setUTCDate(last.getUTCDate() + 30);
  return { first: date, last: last.toISOString().slice(0, 10) };
}

export function nextScheduleRefresh(date, slots, now = new Date()) {
  const local = dhakaClock(now);
  if (date < local.date) return null;
  const [hour, minute] = local.time.split(":").map(Number);
  const next = date === local.date && slots.find((slot) => !slot.is_elapsed && slot.start_time > local.time);
  const [nextHour, nextMinute] = next ? next.start_time.split(":").map(Number) : [24, 0];
  const minutes = (nextHour - hour) * 60 + nextMinute - minute;
  return minutes * 60000 - now.getSeconds() * 1000 - now.getMilliseconds() + 100;
}

export function formatAppointmentDate(value) {
  return isCalendarDate(value) ? calendarLabel.format(new Date(`${value}T00:00:00Z`)) : "Date unavailable";
}

export function normalizeSlots(slots = []) {
  const values = Array.isArray(slots) ? slots : [];
  return [...new Set(values.filter((slot) => Number.isInteger(slot) && Object.hasOwn(slotTimes, slot)))]
    .sort((first, second) => first - second);
}

export function isQuoteExpired(expiresAt) {
  const expires = Date.parse(expiresAt);
  return !Number.isFinite(expires) || expires <= Date.now();
}

function formatClock(value) {
  const [hour, minute] = value.split(":").map(Number);
  return `${hour % 12 || 12}:${String(minute).padStart(2, "0")} ${hour < 12 ? "AM" : "PM"}`;
}

export function formatSlotTime(start, end) {
  return `${formatClock(start)} – ${formatClock(end)}`;
}

export function formatBookingSlot(number) {
  return formatSlotTime(...slotTimes[number]);
}

export function canRescheduleBooking(booking, now) {
  if (booking.status === "pending") return true;
  if (booking.status !== "accepted" || !isCalendarDate(booking.appointment_date)) return false;
  const first = normalizeSlots(booking.slot_numbers)[0];
  if (!first) return false;
  const clock = dhakaClock(now);
  return `${booking.appointment_date}T${slotTimes[first][0]}` > `${clock.date}T${clock.time}`;
}

function minorUnits(value) {
  const amount = String(value);
  if (!/^\d+(?:\.\d{1,2})?$/.test(amount)) return null;
  const [whole, fraction = ""] = amount.split(".");
  return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"));
}

function decimalAmount(amount) {
  return `${amount / 100n}.${String(amount % 100n).padStart(2, "0")}`;
}

export function estimateReschedule(services, current, currentSlotCount, nextSlotCount) {
  const prices = services.map((service) => minorUnits(service.agreed_price));
  const fee = minorUnits(current.platform_fee);
  const currentTax = minorUnits(current.tax_amount);
  if (!nextSlotCount || !prices.length || prices.includes(null) || fee === null || currentTax === null) return null;
  const subtotal = prices.reduce((total, price) => total + price, 0n) * BigInt(nextSlotCount);
  const tax = nextSlotCount === currentSlotCount ? currentTax : (subtotal + 5n) / 10n;
  return {
    subtotal: decimalAmount(subtotal),
    platform_fee: decimalAmount(fee),
    tax_amount: decimalAmount(tax),
    final_total: decimalAmount(subtotal + fee + tax),
  };
}
