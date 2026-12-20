import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import { useAdminAuth } from "../context/AdminAuthContext.js";
import AdminAuthProvider from "../context/AdminAuthProvider.jsx";
import AdminLayout from "../layouts/AdminLayout.jsx";
import NotFoundPage from "../pages/NotFoundPage.jsx";
import AdminDashboardPage from "../pages/admin/AdminDashboardPage.jsx";
import AdminDisputeDetailsPage from "../pages/admin/AdminDisputeDetailsPage.jsx";
import AdminDisputesPage from "../pages/admin/AdminDisputesPage.jsx";
import AdminVerificationsPage from "../pages/admin/AdminVerificationsPage.jsx";
import AdminLoginPage from "../pages/admin/AdminLoginPage.jsx";
import AdminRefundsPage from "../pages/admin/AdminRefundsPage.jsx";
import "../layouts/AdminPages.css";

function SessionCheck({ status, retry }) {
  return (
    <main className="admin-session-status">
      {status === "initializing" ? <p role="status">Checking admin session…</p> : (
        <div className="admin-feedback admin-feedback--error">
          <p role="alert">Could not verify the admin session.</p>
          <button type="button" className="admin-button" onClick={retry}>Try again</button>
        </div>
      )}
    </main>
  );
}

function AdminGate({ mode }) {
  const { status, account, retry } = useAdminAuth();
  const { status: memberStatus } = useAuth();
  if (status === "initializing" || status === "unavailable") return <SessionCheck status={status} retry={retry} />;
  const signedIn = status === "authenticated" && account?.role === "admin";

  if (mode === "login") return signedIn ? <Navigate to="/admin/dashboard" replace /> : <AdminLoginPage />;
  if (!signedIn && memberStatus === "authenticated") return <NotFoundPage />;
  if (mode === "index") return <Navigate to={signedIn ? "/admin/dashboard" : "/admin/login"} replace />;
  return signedIn ? <Outlet /> : <Navigate to="/admin/login" replace />;
}

export default function AdminRoutes() {
  return (
    <AdminAuthProvider>
      <Routes>
        <Route index element={<AdminGate mode="index" />} />
        <Route path="login" element={<AdminGate mode="login" />} />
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
    </AdminAuthProvider>
  );
}
