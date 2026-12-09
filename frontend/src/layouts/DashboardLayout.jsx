import { useEffect, useRef, useState } from "react";
import { Outlet } from "react-router-dom";
import DashboardHeader from "../components/dashboard/DashboardHeader.jsx";
import Sidebar from "../components/dashboard/Sidebar.jsx";
import "./DashboardLayout.css";

const mobileQuery = "(max-width: 768px)";

export default function DashboardLayout({ title }) {
  const [isMobile, setIsMobile] = useState(() => window.matchMedia(mobileQuery).matches);
  const [isSidebarOpen, setIsSidebarOpen] = useState(() => !isMobile);
  const toggleRef = useRef(null);
  const isOverlayOpen = isMobile && isSidebarOpen;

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
        title={title}
        isSidebarOpen={isSidebarOpen}
        onToggleSidebar={() => setIsSidebarOpen((open) => !open)}
        toggleRef={toggleRef}
      />
      <Sidebar isOpen={isSidebarOpen} />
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
