import { useRef, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { assistantPath } from "../../routes/assistantPath.js";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { earningsPath } from "../../routes/earningsPath.js";
import { landingPaths } from "../../routes/landingPath.js";
import { transactionPaths } from "../../routes/transactionPaths.js";
import "./Sidebar.css";

const icons = {
  home: "M3 10 12 3l9 7v11h-6v-7H9v7H3Z",
  dashboard: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  services: "M3 7h18v14H3zM8 7V3h8v4M3 12h18M10 12v2h4v-2",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6",
  assistant: "M10 4c1 6 2 7 8 8-6 1-7 2-8 8-1-6-2-7-8-8 6-1 7-2 8-8Zm9-2v5m-2.5-2.5h5M19 17v4m-2-2h4",
  calendar: "M3 5h18v16H3zM3 10h18M7 3v4m10-4v4M7 14h2m3 0h2m-7 3h2",
  messages: "M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-6 4V6a2 2 0 0 1 2-2ZM8 9h8m-8 4h5",
  reviews: "M12 2l3 6.5 7 1-5 5 1.2 7L12 18l-6.2 3.5 1.2-7-5-5 7-1Z",
  bookings: "M9 5H5v16h14V5h-4M9 3h6v4H9zM8 14l3 3 5-6",
  transactions: "M3 8h18l-4-4m4 12H3l4 4",
  verification: "M12 2 3.5 6v5c0 5 4 9 8.5 11 4.5-2 8.5-6 8.5-11V6Zm-4 10 3 3 5-6",
  earnings: "M3 3v18h18M8 16v-4m5 4V6m5 10V9",
  disputes: "M12 3 2 21h20ZM12 10v4m0 3v.1",
  refunds: "M3 4v6h6m-6 0a9 9 0 1 1 2 8",
  logout: "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4m7 14 5-5-5-5m5 5H9",
};

const memberLinks = (role) => [
  [`/${role}/calendar`, "Calendar", "calendar"],
  [`/${role}/messages`, "Messages", "messages"],
  [`/${role}/reviews`, "Reviews", "reviews"],
];

const navigation = {
  customer: [
    [landingPaths.customer, "Home", "home"],
    ["/customer/search", "Search", "search"],
    [assistantPath, "AI Assistant", "assistant"],
    ...memberLinks("customer"),
    [bookingPaths.customer, "My Bookings", "bookings"],
    [transactionPaths.customer, "Transactions", "transactions"],
  ],
  provider: [
    [landingPaths.provider, "Dashboard", "dashboard"],
    ["/provider/services", "My Services", "services"],
    ...memberLinks("provider"),
    [bookingPaths.provider, "Bookings", "bookings"],
    ["/provider/verification", "Verification", "verification"],
    [earningsPath, "Earnings", "earnings"],
    [transactionPaths.provider, "Transactions", "transactions"],
  ],
  admin: [
    ["/admin/dashboard", "Dashboard", "dashboard"],
    ["/admin/disputes", "Disputes", "disputes"],
    ["/admin/verifications", "Verifications", "verification"],
    ["/admin/refunds", "Refunds", "refunds"],
  ],
};

function Icon({ name }) {
  return (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={icons[name]} />
    </svg>
  );
}

export default function Sidebar({ id = "dashboard-sidebar", role, profile, logout, isOpen, onNavigate }) {
  const navigate = useNavigate();
  const logoutPending = useRef(false);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const [error, setError] = useState("");
  const [failedImage, setFailedImage] = useState(null);

  async function handleLogout() {
    if (logoutPending.current) return;
    logoutPending.current = true;
    setError("");
    setIsLoggingOut(true);
    try {
      await logout();
      navigate(role === "admin" ? "/admin/login" : "/login", { replace: true });
    } catch (err) {
      setError(role === "admin" ? "Could not log out. Please try again." : err.message);
    } finally {
      logoutPending.current = false;
      setIsLoggingOut(false);
    }
  }

  const name = profile?.name?.trim() || { admin: "Administrator", customer: "Customer", provider: "Provider" }[role];
  const image = profile?.profile_pic_path;
  const initials = name.split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase()).join("");
  const identity = (
    <>
      {/^https?:\/\//.test(image) && image !== failedImage ? (
        <img src={image} onError={() => setFailedImage(image)} alt="" className="dashboard-sidebar__profile-image" />
      ) : (
        <span className="dashboard-sidebar__profile-placeholder" aria-hidden="true">{initials}</span>
      )}
      <span className="dashboard-sidebar__profile-name">{name}</span>
    </>
  );

  return (
    <aside id={id} className="dashboard-sidebar" inert={!isOpen} aria-label="Dashboard sidebar">
      <img className="dashboard-sidebar__brand" src={import.meta.env.BASE_URL + "KaajShongi_logo.png"}
        alt="KaajShongi" width="1448" height="1086" />
      <nav className="dashboard-sidebar__nav" aria-label={role === "admin" ? "Admin" : "Main"}>
        {navigation[role]?.map(([to, label, icon]) => (
          <NavLink key={to} to={to} className="dashboard-sidebar__nav-link" onClick={onNavigate}>
            <Icon name={icon} />
            {label}
          </NavLink>
        ))}
      </nav>
      <div className="dashboard-sidebar__actions">
        {error && <p className="dashboard-sidebar__error" role="alert">{error}</p>}
        {role === "provider" ? (
          <NavLink to="/provider/profile" className="dashboard-sidebar__profile" onClick={onNavigate}>
            {identity}
          </NavLink>
        ) : (
          <div className="dashboard-sidebar__profile">{identity}</div>
        )}
        <button type="button" className="dashboard-sidebar__logout" onClick={handleLogout} disabled={isLoggingOut}>
          <Icon name="logout" />
          {isLoggingOut ? "Logging out…" : "Logout"}
        </button>
      </div>
    </aside>
  );
}
