
import { useEffect, useRef, useState } from "react";
import { NavLink } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth.js";
import { assistantPath } from "../../routes/assistantPath.js";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { earningsPath } from "../../routes/earningsPath.js";
import { landingPaths } from "../../routes/landingPath.js";
import { transactionPaths } from "../../routes/transactionPaths.js";
import { getJson } from "../../services/api.js";
import "./Sidebar.css";

export default function Sidebar({ isOpen, onNavigate }) {
  const { logout, account } = useAuth();
  const logoutPending = useRef(false);

  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const [error, setError] = useState("");
  const [profile, setProfile] = useState(null);

  useEffect(() => {
    if (!account?.id || account.role !== "provider") {
      setProfile(null);
      return;
    }

    let isCurrent = true;

    async function loadProfile() {
      try {
        const data = await getJson(
          `/api/marketplace/providers/${account.id}`
        );

        if (isCurrent) {
          setProfile(data);
        }
      } catch {
        if (isCurrent) {
          setProfile(null);
        }
      }
    }

    loadProfile();

    return () => {
      isCurrent = false;
    };
  }, [account?.id, account?.role]);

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

  function navLinkClass({ isActive }) {
    return isActive
      ? "dashboard-sidebar__nav-link is-active"
      : "dashboard-sidebar__nav-link";
  }

  const initials = profile?.name
    ? profile.name
        .split(" ")
        .filter(Boolean)
        .slice(0, 2)
        .map((part) => part[0].toUpperCase())
        .join("")
    : "P";

  const hasProfileImage =
    profile?.profile_pic_path?.startsWith("https://") ||
    profile?.profile_pic_path?.startsWith("http://");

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
          <NavLink to={landingPaths.customer} end className={navLinkClass} onClick={onNavigate}>
            Home
          </NavLink>

          <NavLink to="/search" className={navLinkClass} onClick={onNavigate}>
            Search
          </NavLink>

          <NavLink to={assistantPath} className={navLinkClass} onClick={onNavigate}>
            AI Assistant
          </NavLink>

          <NavLink to="/calendar" className={navLinkClass} onClick={onNavigate}>
            Calendar
          </NavLink>

          <NavLink to="/messages" className={navLinkClass} onClick={onNavigate}>
            Messages
          </NavLink>

          <NavLink to="/reviews" className={navLinkClass} onClick={onNavigate}>
            Reviews
          </NavLink>

          <NavLink to={bookingPaths.customer} className={navLinkClass} onClick={onNavigate}>
            My Bookings
          </NavLink>
          <NavLink to={transactionPaths.customer} className={navLinkClass} onClick={onNavigate}>
            Transactions
          </NavLink>
        </nav>
      )}

      {account?.role === "provider" && (
        <nav className="dashboard-sidebar__nav">
          <NavLink to={landingPaths.provider} end className={navLinkClass} onClick={onNavigate}>
            Dashboard
          </NavLink>

          <NavLink to="/calendar" className={navLinkClass} onClick={onNavigate}>
            Calendar
          </NavLink>

          <NavLink to="/messages" className={navLinkClass} onClick={onNavigate}>
            Messages
          </NavLink>

          <NavLink to="/reviews" className={navLinkClass} onClick={onNavigate}>
            Reviews
          </NavLink>

          <NavLink to={bookingPaths.provider} className={navLinkClass} onClick={onNavigate}>
            Bookings
          </NavLink>
          <NavLink to={earningsPath} className={navLinkClass} onClick={onNavigate}>
            Earnings
          </NavLink>
          <NavLink to={transactionPaths.provider} className={navLinkClass} onClick={onNavigate}>
            Transactions
          </NavLink>
        </nav>
      )}

      <div className="dashboard-sidebar__actions">
        {error && (
          <p className="dashboard-sidebar__error" role="alert">
            {error}
          </p>
        )}

        {account?.role === "provider" && (
          <NavLink
            to="/provider/profile"
            className="dashboard-sidebar__profile"
            onClick={onNavigate}
          >
            {hasProfileImage ? (
              <img
                src={profile.profile_pic_path}
                alt=""
                className="dashboard-sidebar__profile-image"
              />
            ) : (
              <span className="dashboard-sidebar__profile-placeholder">
                {initials}
              </span>
            )}

            <span className="dashboard-sidebar__profile-name">
              {profile?.name || "Provider"}
            </span>
          </NavLink>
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
