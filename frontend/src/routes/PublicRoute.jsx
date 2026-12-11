import { Navigate, Outlet } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import { getLandingPath } from "./landingPath.js";

export default function PublicRoute() {
  const { status, account } = useAuth();
  if (status === "initializing") return null;
  if (status === "authenticated") {
    const destination = getLandingPath(account?.role);
    return destination ? <Navigate to={destination} replace /> : <NotFoundPage />;
  }

  return <Outlet />;
}
