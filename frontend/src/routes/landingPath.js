export const landingPaths = {
  customer: "/home",
  provider: "/dashboard",
};

export function getLandingPath(role) {
  return Object.hasOwn(landingPaths, role) ? landingPaths[role] : null;
}
