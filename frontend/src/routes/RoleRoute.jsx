import { Outlet } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import NotFoundPage from "../pages/NotFoundPage.jsx";

export default function RoleRoute({ role }) {
  const { account } = useAuth();
  return account?.role === role ? <Outlet /> : <NotFoundPage />;
}
