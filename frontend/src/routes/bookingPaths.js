import { matchPath } from "react-router-dom";

export const bookingPaths = {
  customer: "/customer/bookings",
  provider: "/provider/bookings",
};

export const customerBookingInvoiceRoute = `${bookingPaths.customer}/:bookingId/invoice`;

export function getCheckoutReturnState(search) {
  const value = new URLSearchParams(search).get("checkout");
  if (value === "returned" || value === "cancelled") return value;
  return null;
}

export function getCheckoutReturnLocation(location) {
  if (typeof location?.pathname !== "string") return null;
  if (!matchPath(`${bookingPaths.customer}/:bookingId`, location.pathname)) return null;
  const checkout = getCheckoutReturnState(location.search);
  if (!checkout) return null;
  return { pathname: location.pathname, search: `?checkout=${checkout}` };
}

export function getSubscriptionReturnLocation(location) {
  if (location?.pathname !== "/provider/verification") return null;
  const checkout = getCheckoutReturnState(location.search);
  return checkout ? { pathname: location.pathname, search: `?checkout=${checkout}` } : null;
}
