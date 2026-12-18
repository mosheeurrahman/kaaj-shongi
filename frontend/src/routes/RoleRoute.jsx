import { matchRoutes, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import { assistantPath } from "./assistantPath.js";
import { bookingPaths, customerBookingInvoiceRoute } from "./bookingPaths.js";
import { earningsPath } from "./earningsPath.js";
import { landingPaths } from "./landingPath.js";
import { transactionPaths } from "./transactionPaths.js";

const roleRestrictedRoutes = [
  { path: assistantPath, role: "customer" },
  { path: customerBookingInvoiceRoute, role: "customer" },
  { path: earningsPath, role: "provider" },
  { path: `${earningsPath}/jobs/:bookingId`, role: "provider" },
  { path: "/services/:serviceId/book", role: "customer" },
  ...Object.entries(landingPaths).map(([role, path]) => ({ path, role })),
  ...Object.entries(transactionPaths).map(([role, path]) => ({ path, role })),
  ...Object.entries(bookingPaths).flatMap(([role, path]) => [
    { path, role },
    { path: `${path}/:bookingId`, role },
  ]),
];

export default function RoleRoute() {
  const { status, account } = useAuth();
  const { pathname } = useLocation();
  if (status === "initializing") return null;

  const requiredRole = matchRoutes(roleRestrictedRoutes, pathname)?.[0].route.role;

  return requiredRole && account?.role !== requiredRole ? <NotFoundPage /> : <Outlet />;
}
