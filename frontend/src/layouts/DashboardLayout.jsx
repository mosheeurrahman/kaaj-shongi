import { useEffect, useRef, useState } from "react";
import { Outlet, useLocation, useMatch } from "react-router-dom";
import DashboardHeader from "../components/dashboard/DashboardHeader.jsx";
import Sidebar from "../components/dashboard/Sidebar.jsx";
import { assistantPath } from "../routes/assistantPath.js";
import { bookingPaths } from "../routes/bookingPaths.js";
import { landingPaths } from "../routes/landingPath.js";
import "./DashboardLayout.css";

const mobileQuery = "(max-width: 768px)";

export default function DashboardLayout({ title }) {
  const [isMobile, setIsMobile] = useState(() => window.matchMedia(mobileQuery).matches);
  const [isSidebarOpen, setIsSidebarOpen] = useState(() => !isMobile);
  const toggleRef = useRef(null);
  const location = useLocation();
  const isCustomerHome = useMatch(landingPaths.customer);
  const isCustomerBookings = useMatch(`${bookingPaths.customer}/*`);
  const isProviderBookings = useMatch(`${bookingPaths.provider}/*`);

  const isOverlayOpen = isMobile && isSidebarOpen;

  let pageTitle = isCustomerBookings
    ? "My Bookings"
    : location.pathname.endsWith("/book")
      ? "Book Service"
      : location.pathname.startsWith("/services/")
        ? "Service Details"
        : isCustomerHome ? "Home" : title;

  if (location.pathname === assistantPath) pageTitle = "AI Assistant";

  useEffect(() => {
    const media = window.matchMedia(mobileQuery);

    function handleBreakpoint({ matches }) {
      setIsMobile(matches);
      setIsSidebarOpen(!matches);
    }

    media.addEventListener("change", handleBreakpoint);
    return () => media.removeEventListener("change", handleBreakpoint);
  }, []);

  function closeSidebar() {
    setIsSidebarOpen(false);
    toggleRef.current?.focus();
  }

  useEffect(() => {
    if (!isOverlayOpen) return;

    function handleEscape(event) {
      if (event.key === "Escape") closeSidebar();
    }

    window.addEventListener("keydown", handleEscape);
    return () => window.removeEventListener("keydown", handleEscape);
  }, [isOverlayOpen]);

  return (
    <div className="dashboard-layout" data-sidebar-open={isSidebarOpen}>
      <DashboardHeader
        title={isProviderBookings ? "Booking Management" : pageTitle}
        isSidebarOpen={isSidebarOpen}
        onToggleSidebar={() => setIsSidebarOpen((open) => !open)}
        toggleRef={toggleRef}
      />

      <Sidebar isOpen={isSidebarOpen} onNavigate={isMobile ? closeSidebar : undefined} />

      {isOverlayOpen && (
        <button
          type="button"
          className="dashboard-layout__backdrop"
          aria-label="Close sidebar"
          tabIndex={-1}
          onClick={closeSidebar}
        />
      )}

      <main className="dashboard-layout__main" inert={isOverlayOpen}>
        <Outlet />
      </main>
    </div>
  );
}
