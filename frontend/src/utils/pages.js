const customerPages = { "/": "home", "/search": "search", "/bookings": "bookings" };
const providerPages = {
  "/dashboard": "dashboard",
  "/account/profile": "profile",
  "/account/services": "inventory",
  "/account/portfolio": "portfolio",
  "/account/booking-requests": "requests",
};
const customerDetailPages = {
  services: "service",
  providers: "provider",
  book: "booking",
  bookings: "bookingDetails",
};

export function homeFor(role) {
  return role === "provider" ? "/dashboard" : "/";
}

export function pageFor(pathname, role) {
  if (role === "provider") {
    return { name: Object.hasOwn(providerPages, pathname) ? providerPages[pathname] : "dashboard" };
  }
  if (role !== "customer") {
    return { name: pathname === "/login" ? "login" : pathname === "/signup" ? "signup" : "landing" };
  }

  if (Object.hasOwn(customerPages, pathname)) return { name: customerPages[pathname] };
  const match = pathname.match(/^\/([^/]+)\/([^/]+)$/);
  if (match && Object.hasOwn(customerDetailPages, match[1])) {
    try {
      return { name: customerDetailPages[match[1]], id: decodeURIComponent(match[2]) };
    } catch {
      return { name: "home" };
    }
  }
  return { name: "home" };
}

export function pageAfterSignIn(returnTo, role) {
  if (!returnTo?.startsWith("/") || returnTo.startsWith("//")) return homeFor(role);
  const url = new URL(returnTo, "https://kaajshongi.invalid");
  if (url.origin !== "https://kaajshongi.invalid") return homeFor(role);
  const { name } = pageFor(url.pathname, role);
  if (name === "home" || name === "dashboard") return homeFor(role);
  return url.pathname + url.search;
}
