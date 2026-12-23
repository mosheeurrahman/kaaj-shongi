import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import { getCheckoutReturnLocation, getSubscriptionReturnLocation } from "./bookingPaths.js";
import { getLandingPath } from "./landingPath.js";

export default function PublicRoute() {
  const { status, account } = useAuth();
  const { state } = useLocation();
  if (status === "initializing") return null;
  if (status === "authenticated") {
    if (account?.role === "customer") {
      const checkoutReturn = getCheckoutReturnLocation(state?.checkoutReturn);
      if (checkoutReturn) return <Navigate to={checkoutReturn} replace />;
    }
    if (account?.role === "provider") {
      const subscriptionReturn = getSubscriptionReturnLocation(state?.checkoutReturn);
      if (subscriptionReturn) return <Navigate to={subscriptionReturn} replace />;
    }
    const calendar = state?.calendarReturn;
    const calendarPath = `/${account.role}/calendar`;
    if (account.role !== "admin" && (calendar?.pathname === "/calendar" || calendar?.pathname === calendarPath)) {
      const google = new URLSearchParams(calendar.search).get("google");
      if (google) return <Navigate to={{ pathname: calendarPath, search: `?google=${encodeURIComponent(google)}` }} replace />;
    }
    const destination = getLandingPath(account?.role);
    return destination ? <Navigate to={destination} replace /> : <NotFoundPage />;
  }

  return <Outlet />;
}
