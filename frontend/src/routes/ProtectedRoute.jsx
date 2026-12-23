import { Navigate, Outlet, useLocation } from "react-router-dom";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { getCheckoutReturnLocation, getSubscriptionReturnLocation } from "./bookingPaths.js";

export default function ProtectedRoute() {
  const { status, account } = useAuth();
  const location = useLocation();
  if (status === "initializing") return null;
  if (account?.role === "admin") return <NotFoundPage />;
  if (status === "authenticated") return <Outlet />;

  const checkoutReturn = getCheckoutReturnLocation(location) ?? getSubscriptionReturnLocation(location);
  const { pathname, search } = location;
  const calendarReturn = pathname.endsWith("/calendar") ? { pathname, search } : null;
  return <Navigate to="/login" replace state={{ checkoutReturn, calendarReturn }} />;
}
