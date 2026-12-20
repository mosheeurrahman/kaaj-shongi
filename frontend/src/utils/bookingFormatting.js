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

export function formatPaymentAmount(poisha) {
  if (!Number.isSafeInteger(poisha) || poisha < 0) return "Not available";
  const digits = String(poisha).padStart(3, "0");
  return formatBookingAmount(`${digits.slice(0, -2)}.${digits.slice(-2)}`);
}

export function formatBookingTime(value) {
  if (!value) return "Not available";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Not available" : bookingTimestamp.format(date);
}

export function bookingStatusLabel(status) {
  if (status === "partially_refunded") return "Partially refunded";
  if (status === "on_the_way") return "On the Way";
  if (status === "in_progress") return "In Progress";
  if (status === "awaiting_otp") return "Awaiting OTP Verification";
  return status ? status[0].toUpperCase() + status.slice(1) : "Unknown";
}

export function formatServiceDuration(seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return [hours && `${hours} hr`, minutes && `${minutes} min`, `${seconds % 60} sec`].filter(Boolean).join(" ");
}
