import { Navigate, Outlet } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";

export default function ProtectedRoute() {
  const { status } = useAuth();
  if (status === "initializing") return null;
  return status === "authenticated" ? <Outlet /> : <Navigate to="/login" replace />;
}
