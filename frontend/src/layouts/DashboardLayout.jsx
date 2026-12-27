import { Suspense, useCallback, useEffect, useState } from "react";
import { getProviderProfile } from "../services/marketplaceService.js";
import { Outlet, matchRoutes, useLocation } from "react-router-dom";
import DashboardHeader from "../components/dashboard/DashboardHeader.jsx";
import Sidebar from "../components/dashboard/Sidebar.jsx";
import Footer from "../components/common/Footer.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { landingPaths } from "../routes/landingPath.js";
import { useDashboardSidebar } from "../hooks/useDashboardSidebar.js";
import "./DashboardLayout.css";

export default function DashboardLayout({ pages }) {
  const { account, logout } = useAuth();
  const location = useLocation();
  const page = matchRoutes(pages, location)?.[0].route;
  const pageLoadsProfile = [landingPaths.provider, "/provider/profile", "/provider/services"].includes(page?.path);
  const providerId = account?.role === "provider" ? account.id : null;
  const [identity, setIdentity] = useState(null);
  const profile = identity?.id === providerId ? identity : null;
  const updateIdentity = useCallback(({ name, profile_pic_path }) => {
    setIdentity({ id: providerId, name, profile_pic_path });
  }, [providerId]);

  // Reuse identity data on pages that already fetch it.
  useEffect(() => {
    if (!providerId || pageLoadsProfile || profile) return;
    const controller = new AbortController();
    getProviderProfile(providerId, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) updateIdentity(data);
      })
      .catch(() => { /* The profile link still works without a preview. */ });
    return () => controller.abort();
  }, [providerId, pageLoadsProfile, profile, updateIdentity]);

  return (
    <PortalLayout role={account.role} title={page?.title} profile={profile ?? account} logout={logout}>
      <Suspense fallback={<p role="status">Loading…</p>}>
        <Outlet context={updateIdentity} />
      </Suspense>
    </PortalLayout>
  );
}

export function PortalLayout({ role, title, profile, logout, children }) {
  const { isSidebarOpen, isOverlayOpen, toggleRef, closeSidebar, onNavigate, toggleSidebar } = useDashboardSidebar();
  const sidebarId = `${role}-sidebar`;

  return (
    <div className="dashboard-layout" data-sidebar-open={isSidebarOpen}>
      <DashboardHeader
        title={title}
        sidebarId={sidebarId}
        showNotifications={role === "customer"}
        isSidebarOpen={isSidebarOpen}
        onToggleSidebar={toggleSidebar}
        toggleRef={toggleRef}
      />
      <Sidebar id={sidebarId} role={role} profile={profile} logout={logout}
        isOpen={isSidebarOpen} onNavigate={onNavigate} />
      {isOverlayOpen && (
        <button type="button" className="dashboard-layout__backdrop" aria-label="Close sidebar"
          tabIndex={-1} onClick={closeSidebar} />
      )}
      <div className="dashboard-layout__main" inert={isOverlayOpen}>
        <main>{children}</main>
        <Footer />
      </div>
    </div>
  );
}
