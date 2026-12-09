import "./DashboardHeader.css";

export default function DashboardHeader({ title, isSidebarOpen, onToggleSidebar, toggleRef }) {
  return (
    <header className="dashboard-header">
      <button
        ref={toggleRef}
        type="button"
        className="dashboard-header__toggle"
        aria-controls="dashboard-sidebar"
        aria-expanded={isSidebarOpen}
        aria-label={isSidebarOpen ? "Close sidebar" : "Open sidebar"}
        onClick={onToggleSidebar}
      >
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
          <path d="M4 6h16M4 12h16M4 18h16" />
        </svg>
      </button>
      <h1>{title}</h1>
    </header>
  );
}
