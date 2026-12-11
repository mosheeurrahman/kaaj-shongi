const wholeAmount = new Intl.NumberFormat("en-BD");
const bookingTimestamp = new Intl.DateTimeFormat("en-BD", {
  timeZone: "Asia/Dhaka",
  dateStyle: "medium",
  timeStyle: "short",
});

export function formatBookingAmount(value) {
  const amount = String(value);
  if (!/^\d+(?:\.\d{1,2})?$/.test(amount)) return "Not available";

  const [whole, fraction = ""] = amount.split(".");
  return `\u09f3${wholeAmount.format(BigInt(whole))}.${fraction.padEnd(2, "0")}`;
}

export function formatBookingTime(value) {
  if (!value) return "Not available";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Not available" : bookingTimestamp.format(date);
}

export function bookingStatusLabel(status) {
  return status[0].toUpperCase() + status.slice(1);
}
