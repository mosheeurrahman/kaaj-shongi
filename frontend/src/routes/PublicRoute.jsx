import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import { getCheckoutReturnLocation } from "./bookingPaths.js";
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
    const destination = getLandingPath(account?.role);
    return destination ? <Navigate to={destination} replace /> : <NotFoundPage />;
  }

  return <Outlet />;
}
