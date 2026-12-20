import { Navigate, Outlet, useLocation } from "react-router-dom";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import { hasAdminSession } from "../services/adminService.js";
import { useAuth } from "../hooks/useAuth.js";
import { getCheckoutReturnLocation, getSubscriptionReturnLocation } from "./bookingPaths.js";

export default function ProtectedRoute() {
  const { status } = useAuth();
  const location = useLocation();
  if (status === "initializing") return null;
  if (status === "authenticated") return <Outlet />;
  if (hasAdminSession()) return <NotFoundPage />;

  const checkoutReturn = getCheckoutReturnLocation(location) ?? getSubscriptionReturnLocation(location);
  const { pathname, search } = location;
  const calendarReturn = pathname.endsWith("/calendar") ? { pathname, search } : null;
  return <Navigate to="/login" replace state={{ checkoutReturn, calendarReturn }} />;
}
