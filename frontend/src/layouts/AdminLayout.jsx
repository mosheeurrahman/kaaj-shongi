import { useRef, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import DashboardHeader from "../components/dashboard/DashboardHeader.jsx";
import { useAdminAuth } from "../context/AdminAuthContext.js";
import { useDashboardSidebar } from "../hooks/useDashboardSidebar.js";
import "../components/dashboard/Sidebar.css";
import "./DashboardLayout.css";
import "./AdminLayout.css";

function navClass({ isActive }) {
  return `dashboard-sidebar__nav-link${isActive ? " is-active" : ""}`;
}

export default function AdminLayout() {
  const { account, logout } = useAdminAuth();
  const { isSidebarOpen, isOverlayOpen, toggleRef, closeSidebar, onNavigate, toggleSidebar } = useDashboardSidebar();
  const logoutPending = useRef(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [error, setError] = useState("");

  async function handleLogout() {
    if (logoutPending.current) return;
    logoutPending.current = true;
    setLoggingOut(true);
    setError("");
    try {
      await logout();
    } catch {
      setError("Could not log out. Please try again.");
    } finally {
      logoutPending.current = false;
      setLoggingOut(false);
    }
  }

  return (
    <div className="dashboard-layout admin-layout" data-sidebar-open={isSidebarOpen}>
      <DashboardHeader
        title="Administration"
        isSidebarOpen={isSidebarOpen}
        onToggleSidebar={toggleSidebar}
        toggleRef={toggleRef}
        sidebarId="admin-sidebar"
        showNotifications={false}
      />
      <aside id="admin-sidebar" className="dashboard-sidebar" inert={!isSidebarOpen}>
        <img className="dashboard-sidebar__brand" src={`${import.meta.env.BASE_URL}KaajShongi_logo.png`} alt="KaajShongi" />
        <div className="admin-sidebar__profile">
          <span className="dashboard-sidebar__profile-placeholder">
            <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
              <circle cx="12" cy="8" r="3.25" />
              <path d="M5 20v-1a7 7 0 0 1 14 0v1Z" strokeLinejoin="round" />
            </svg>
          </span>
          <span className="admin-sidebar__name">{account.name}</span>
        </div>
        <nav className="dashboard-sidebar__nav" aria-label="Admin">
          <NavLink to="/admin/dashboard" end className={navClass} onClick={onNavigate}>Dashboard</NavLink>
          <NavLink to="/admin/disputes" className={navClass} onClick={onNavigate}>Disputes</NavLink>
          <NavLink to="/admin/refunds" className={navClass} onClick={onNavigate}>Refunds</NavLink>
        </nav>
        <div className="dashboard-sidebar__actions">
          {error && <p className="dashboard-sidebar__error" role="alert">{error}</p>}
          <button className="dashboard-sidebar__logout" type="button" onClick={handleLogout} disabled={loggingOut}>
            {loggingOut ? "Logging out…" : "Logout"}
          </button>
        </div>
      </aside>
      {isOverlayOpen && (
        <button className="dashboard-layout__backdrop" type="button" aria-label="Close sidebar" tabIndex={-1} onClick={closeSidebar} />
      )}
      <main className="dashboard-layout__main" inert={isOverlayOpen}>
        <Outlet />
      </main>
    </div>
  );
}
