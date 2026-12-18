import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import { getCheckoutReturnLocation } from "./bookingPaths.js";

export default function ProtectedRoute() {
  const { status } = useAuth();
  const location = useLocation();
  if (status === "initializing") return null;
  if (status === "authenticated") return <Outlet />;
  return <Navigate to="/login" replace state={{ checkoutReturn: getCheckoutReturnLocation(location) }} />;
}
