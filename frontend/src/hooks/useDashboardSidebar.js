import { useEffect, useRef, useState } from "react";

const mobileQuery = "(max-width: 768px)";

export function useDashboardSidebar() {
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

  return {
    isSidebarOpen, isOverlayOpen, toggleRef, closeSidebar,
    onNavigate: isMobile ? closeSidebar : undefined,
    toggleSidebar: () => setIsSidebarOpen((open) => !open),
  };
}
