
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { getCustomerBookingNotifications } from "../../services/bookingRequestService.js";
import { bookingStatusLabel } from "../../utils/bookingFormatting.js";
import "./DashboardHeader.css";

export default function DashboardHeader({
  title,
  isSidebarOpen,
  onToggleSidebar,
  toggleRef,
  sidebarId = "dashboard-sidebar",
  showNotifications = false,
}) {
  const navigate = useNavigate();

  const [notifications, setNotifications] = useState([]);
  const [isOpen, setIsOpen] = useState(false);
  const [dismissedIds, setDismissedIds] = useState(() => {
    try {
      return JSON.parse(
        localStorage.getItem("kaajshongi_dismissed_notifications") || "[]"
      );
    } catch {
      return [];
    }
  });
  const [readIds, setReadIds] = useState(() => {
    try {
      return JSON.parse(
        localStorage.getItem("kaajshongi_read_notifications") || "[]"
      );
    } catch {
      return [];
    }
  });

  const dropdownRef = useRef(null);

  useEffect(() => {
    if (!showNotifications) return;

    const controller = new AbortController();
    let loading = false;

    async function loadNotifications() {
      if (document.hidden || loading) return;
      loading = true;
      try {
        const response = await getCustomerBookingNotifications(controller.signal);
        if (!controller.signal.aborted) setNotifications(response?.notifications ?? []);
      } catch {
        // Keep the header usable if notifications cannot be loaded.
      } finally {
        loading = false;
      }
    }

    loadNotifications();
    document.addEventListener("visibilitychange", loadNotifications);
    const interval = window.setInterval(loadNotifications, 15000);

    return () => {
      controller.abort();
      document.removeEventListener("visibilitychange", loadNotifications);
      window.clearInterval(interval);
    };
  }, [showNotifications]);

  useEffect(() => {
    function handleOutsideClick(event) {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target)) {
        setIsOpen(false);
      }
    }

    function handleEscape(event) {
      if (event.key === "Escape") setIsOpen(false);
    }

    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleEscape);

    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);

  const visibleNotifications = notifications.filter(
    (notification) => !dismissedIds.includes(notification.id)
  );

  const unreadCount = visibleNotifications.filter(
    (notification) => !readIds.includes(notification.id)
  ).length;

  function openNotifications() {
    const updatedReadIds = [
      ...new Set([...readIds, ...visibleNotifications.map((item) => item.id)]),
    ];

    setReadIds(updatedReadIds);

    try {
      localStorage.setItem(
        "kaajshongi_read_notifications",
        JSON.stringify(updatedReadIds)
      );
    } catch {
      // Browser storage may be unavailable.
    }

    setIsOpen((open) => !open);
  }

  function dismissNotification(event, notificationId) {
    event.stopPropagation();

    const updatedIds = [...new Set([...dismissedIds, notificationId])];
    setDismissedIds(updatedIds);

    try {
      localStorage.setItem(
        "kaajshongi_dismissed_notifications",
        JSON.stringify(updatedIds)
      );
    } catch {
      // Browser storage may be unavailable.
    }
  }

  function openBooking(notification) {
    setIsOpen(false);
    navigate(`${bookingPaths.customer}/${notification.booking_id}`);
  }

  return (
    <header className="dashboard-header">
      <button
        ref={toggleRef}
        type="button"
        className="dashboard-header__toggle"
        aria-controls={sidebarId}
        aria-expanded={isSidebarOpen}
        aria-label={isSidebarOpen ? "Close sidebar" : "Open sidebar"}
        onClick={onToggleSidebar}
      >
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none"
          stroke="currentColor" strokeWidth="2" strokeLinecap="round"
          aria-hidden="true">
          <path d="M4 6h16M4 12h16M4 18h16" />
        </svg>
      </button>

      <h1>{title}</h1>

      {showNotifications && (
        <div className="dashboard-header__notifications" ref={dropdownRef}>
          <button
            type="button"
            className="dashboard-header__bell"
            aria-label={`Notifications${unreadCount ? `, ${unreadCount} unread` : ""}`}
            aria-expanded={isOpen}
            aria-haspopup="true"
            onClick={openNotifications}
          >
            <svg viewBox="0 0 24 24" width="23" height="23" fill="none"
              stroke="currentColor" strokeWidth="1.8"
              strokeLinecap="round" strokeLinejoin="round"
              aria-hidden="true">
              <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" />
              <path d="M10 21h4" />
            </svg>

            {unreadCount > 0 && (
              <span className="dashboard-header__badge">
                {unreadCount > 99 ? "99+" : unreadCount}
              </span>
            )}
          </button>

          {isOpen && (
            <div className="dashboard-header__dropdown">
              <div className="dashboard-header__dropdown-heading">
                <h2>Notifications</h2>
                <span>{visibleNotifications.length}</span>
              </div>

              {visibleNotifications.length === 0 ? (
                <p className="dashboard-header__empty">
                  No notifications yet.
                </p>
              ) : (
                <div className="dashboard-header__notification-list">
                  {visibleNotifications.map((notification) => (
                    <div
                      key={notification.id}
                      className={`dashboard-header__notification ${
                        readIds.includes(notification.id) ? "" : "is-unread"
                      }`}
                    >
                      <button
                        type="button"
                        className="dashboard-header__notification-main"
                        onClick={() => openBooking(notification)}
                      >
                        <span className="dashboard-header__notification-dot" />
                        <span className="dashboard-header__notification-content">
                          <strong>{notification.service_name}</strong>
                          <span>
                            Booking status:{" "}
                            {bookingStatusLabel(notification.status)}
                          </span>
                          <time dateTime={notification.changed_at}>
                            {new Date(notification.changed_at).toLocaleString()}
                          </time>
                        </span>
                      </button>

                      <button
                        type="button"
                        className="dashboard-header__notification-dismiss"
                        aria-label="Delete notification"
                        title="Delete notification"
                        onClick={(event) =>
                          dismissNotification(event, notification.id)
                        }
                      >
                        ×
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <button
                type="button"
                className="dashboard-header__view-all"
                onClick={() => {
                  setIsOpen(false);
                  navigate(bookingPaths.customer);
                }}
              >
                View My Bookings
              </button>
            </div>
          )}
        </div>
      )}
    </header>
  );
}
