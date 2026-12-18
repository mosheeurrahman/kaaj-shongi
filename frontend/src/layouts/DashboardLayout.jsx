import { Outlet, useLocation, useMatch } from "react-router-dom";
import DashboardHeader from "../components/dashboard/DashboardHeader.jsx";
import Sidebar from "../components/dashboard/Sidebar.jsx";
import { useDashboardSidebar } from "../hooks/useDashboardSidebar.js";
import { assistantPath } from "../routes/assistantPath.js";
import { bookingPaths } from "../routes/bookingPaths.js";
import { earningsPath } from "../routes/earningsPath.js";
import { landingPaths } from "../routes/landingPath.js";
import "./DashboardLayout.css";

export default function DashboardLayout({ title }) {
  const { isSidebarOpen, isOverlayOpen, toggleRef, closeSidebar, onNavigate, toggleSidebar } = useDashboardSidebar();
  const location = useLocation();
  const isCustomerHome = useMatch(landingPaths.customer);
  const isCustomerBookings = useMatch(`${bookingPaths.customer}/*`);
  const isProviderBookings = useMatch(`${bookingPaths.provider}/*`);
  const isProviderEarnings = useMatch(`${earningsPath}/*`);

  let pageTitle = isCustomerBookings
    ? "My Bookings"
    : location.pathname.endsWith("/book")
      ? "Book Service"
      : location.pathname.startsWith("/services/")
        ? "Service Details"
        : isCustomerHome ? "Home" : title;

  if (location.pathname === assistantPath) pageTitle = "AI Assistant";
  if (isProviderEarnings) pageTitle = "Earnings";

  return (
    <div className="dashboard-layout" data-sidebar-open={isSidebarOpen}>
      <DashboardHeader
        title={isProviderBookings ? "Booking Management" : pageTitle}
        isSidebarOpen={isSidebarOpen}
        onToggleSidebar={toggleSidebar}
        toggleRef={toggleRef}
      />

      <Sidebar isOpen={isSidebarOpen} onNavigate={onNavigate} />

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
