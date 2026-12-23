import { Outlet } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import { PortalLayout } from "./DashboardLayout.jsx";

export default function AdminLayout() {
  const { account, logout } = useAuth();
  return (
    <PortalLayout role="admin" title="Administration" profile={account} logout={logout}>
      <Outlet />
    </PortalLayout>
  );
}
