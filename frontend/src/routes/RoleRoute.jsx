import { matchRoutes, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import { landingPaths } from "./landingPath.js";

const roleRestrictedRoutes = [
  ...Object.entries(landingPaths).map(([role, path]) => ({ path, role })),
  { path: "/provider/bookings", role: "provider" },
];

export default function RoleRoute() {
  const { status, account } = useAuth();
  const { pathname } = useLocation();
  if (status === "initializing") return null;

  const requiredRole = matchRoutes(roleRestrictedRoutes, pathname)?.[0].route.role;

  return requiredRole && account?.role !== requiredRole ? <NotFoundPage /> : <Outlet />;
}
