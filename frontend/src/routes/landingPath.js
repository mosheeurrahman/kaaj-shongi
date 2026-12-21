export const landingPaths = {
  customer: "/customer/home",
  provider: "/provider/dashboard",
};

export function getLandingPath(role) {
  if (role === "admin") return "/admin/dashboard";
  return Object.hasOwn(landingPaths, role) ? landingPaths[role] : null;
}
