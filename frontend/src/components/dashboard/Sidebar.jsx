import { useRef, useState } from "react";
import { NavLink } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth.js";
import "./Sidebar.css";

export default function Sidebar({ isOpen }) {
  const { logout, account } = useAuth();
  const logoutPending = useRef(false);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const [error, setError] = useState("");

  async function handleLogout() {
    if (logoutPending.current) return;

    logoutPending.current = true;
    setError("");
    setIsLoggingOut(true);

    try {
      await logout();
    } catch (err) {
      setError(err.message);
    } finally {
      logoutPending.current = false;
      setIsLoggingOut(false);
    }
  }

  return (
    <aside
      id="dashboard-sidebar"
      className="dashboard-sidebar"
      aria-label="Dashboard sidebar"
      inert={!isOpen}
    >
      <img
        className="dashboard-sidebar__brand"
        src={import.meta.env.BASE_URL + "KaajShongi_logo.png"}
        alt="KaajShongi"
        width="1448"
        height="1086"
      />

      {account?.role === "customer" && (
        <nav className="dashboard-sidebar__nav">
          <NavLink
            to="/dashboard"
            end
            className={({ isActive }) =>
              isActive
                ? "dashboard-sidebar__nav-link is-active"
                : "dashboard-sidebar__nav-link"
            }
          >
            Home
          </NavLink>

          <NavLink
            to="/my-bookings"
            className={({ isActive }) =>
              isActive
                ? "dashboard-sidebar__nav-link is-active"
                : "dashboard-sidebar__nav-link"
            }
          >
            My Bookings
          </NavLink>
        </nav>
      )}

      <div className="dashboard-sidebar__actions">
        {error && (
          <p className="dashboard-sidebar__error" role="alert">
            {error}
          </p>
        )}

        <button
          type="button"
          className="dashboard-sidebar__logout"
          onClick={handleLogout}
          disabled={isLoggingOut}
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4m7 14 5-5-5-5m5 5H9" />
          </svg>
          {isLoggingOut ? "Logging out…" : "Logout"}
        </button>
      </div>
    </aside>
  );
}