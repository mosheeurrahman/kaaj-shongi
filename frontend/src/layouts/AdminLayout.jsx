import { Outlet } from "react-router-dom";
import { useAdminAuth } from "../context/AdminAuthContext.js";
import { PortalLayout } from "./DashboardLayout.jsx";

export default function AdminLayout() {
  const { account, logout } = useAdminAuth();
  return (
    <PortalLayout role="admin" title="Administration" profile={account} logout={logout}>
      <Outlet />
    </PortalLayout>
  );
}
