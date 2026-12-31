import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import { getLandingPath } from "./landingPath.js";
import AdminLayout from "../layouts/AdminLayout.jsx";
import Footer from "../components/common/Footer.jsx";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import AdminDashboardPage from "../pages/admin/AdminDashboardPage.jsx";
import AdminDisputeDetailsPage from "../pages/admin/AdminDisputeDetailsPage.jsx";
import AdminDisputesPage from "../pages/admin/AdminDisputesPage.jsx";
import AdminVerificationsPage from "../pages/admin/AdminVerificationsPage.jsx";
import AdminLoginPage from "../pages/admin/AdminLoginPage.jsx";
import AdminRefundsPage from "../pages/admin/AdminRefundsPage.jsx";
import "../layouts/AdminPages.css";

function AdminGate({ mode }) {
  const { account } = useAuth();
  if (mode === "login") return account ? <Navigate to={getLandingPath(account.role)} replace /> : <AdminLoginPage />;
  if (!account) return <Navigate to="/admin/login" replace />;
  if (account.role !== "admin") return <NotFoundPage />;
  return mode === "index" ? <Navigate to="/admin/dashboard" replace /> : <Outlet />;
}

export default function AdminRoutes() {
  return (
    <Routes>
      <Route index element={<AdminGate mode="index" />} />
      <Route path="login" element={<><AdminGate mode="login" /><Footer /></>} />
      <Route element={<AdminGate />}>
        <Route element={<AdminLayout />}>
          <Route path="dashboard" element={<AdminDashboardPage />} />
          <Route path="disputes" element={<AdminDisputesPage />} />
          <Route path="disputes/:disputeId" element={<AdminDisputeDetailsPage />} />
          <Route path="verifications" element={<AdminVerificationsPage />} />
          <Route path="refunds" element={<AdminRefundsPage />} />
        </Route>
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
