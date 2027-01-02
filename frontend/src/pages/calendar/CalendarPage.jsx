import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth.js";
import { bookingPaths } from "../../routes/bookingPaths.js";
import { bookingStatusLabel } from "../../utils/bookingFormatting.js";
import { isBookingAccessError } from "../../utils/bookingAccess.js";
import {
  disconnectGoogleCalendar,
  fetchCalendarStatus,
  fetchGoogleConnectUrl,
  fetchPersonalAppointments,
  syncAllAcceptedBookings,
  syncBookingToGoogleCalendar,
} from "../../services/calendarService.js";
import "./CalendarPage.css";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function formatMonthParam(dateObj) {
  const y = dateObj.getFullYear();
  const m = String(dateObj.getMonth() + 1).padStart(2, "0");
  return `${y}-${m}`;
}

function formatMonthHeading(dateObj) {
  return dateObj.toLocaleDateString("en-US", { month: "long", year: "numeric" });
}

function formatIsoDate(dateObj) {
  const y = dateObj.getFullYear();
  const m = String(dateObj.getMonth() + 1).padStart(2, "0");
  const d = String(dateObj.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function formatReadableDate(isoDate) {
  if (!isoDate) return "";
  const [y, m, d] = isoDate.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-BD", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function formatTime12(hhmm) {
  if (!hhmm) return "";
  const [h, m] = hhmm.split(":").map(Number);
  const period = h >= 12 ? "PM" : "AM";
  const hour12 = h % 12 === 0 ? 12 : h % 12;
  return `${hour12}:${String(m).padStart(2, "0")} ${period}`;
}

export default function CalendarPage() {
  const { account } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  const [currentMonth, setCurrentMonth] = useState(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  });
  const [todayIso] = useState(() => formatIsoDate(new Date()));
  const [selectedDate, setSelectedDate] = useState("");
  // -- calendar: Filter state controlling whether past appointments are requested
  const [includePast, setIncludePast] = useState(false);

  const [calStatus, setCalStatus] = useState(null);
  const [appointments, setAppointments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(() => {
    const g = searchParams.get("google");
    if (g === "denied") return "Google Calendar connection was cancelled.";
    if (g === "unconfigured") return "Google Calendar OAuth credentials are not configured on the backend.";
    if (g && g !== "connected") return "Could not complete Google Calendar connection. Please try again.";
    return "";
  });
  const [notice, setNotice] = useState(() =>
    searchParams.get("google") === "connected"
      ? "Google Calendar connected! New accepted bookings will sync automatically."
      : ""
  );
  const [busyAction, setBusyAction] = useState("");

  const monthParam = formatMonthParam(currentMonth);
  const roleBookingBase =
    account?.role === "provider" ? bookingPaths.provider : bookingPaths.customer;

  const showCalendarError = useCallback((error, fallback) => {
    if (isBookingAccessError(error)) {
      setCalStatus(null);
      setAppointments([]);
    }
    setError(error.message || fallback);
  }, []);

  // -- calendar: Loads Google Calendar status and appointments for the active month
  const loadCalendarData = useCallback((signal) => {
    return Promise.all([
      fetchCalendarStatus(signal),
      fetchPersonalAppointments({ month: monthParam, includePast, signal }),
    ]).then(([status, data]) => {
      if (signal?.aborted) return;
      setCalStatus(status);
      setAppointments(Array.isArray(data?.appointments) ? data.appointments : []);
      setError("");
    }).catch((err) => {
      if (!signal?.aborted && err.name !== "AbortError") {
        showCalendarError(err, "Failed to load calendar data.");
      }
    }).finally(() => {
      if (!signal?.aborted) setLoading(false);
    });
  }, [monthParam, includePast, showCalendarError]);

  useEffect(() => {
    const controller = new AbortController();
    void loadCalendarData(controller.signal);
    return () => controller.abort();
  }, [loadCalendarData]);

  useEffect(() => {
    if (searchParams.get("google")) {
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  const appointmentsByDate = useMemo(() => {
    const grouped = new Map();
    for (const appt of appointments) {
      const key = appt.appointment_date;
      if (!grouped.has(key)) grouped.set(key, []);
      grouped.get(key).push(appt);
    }
    return grouped;
  }, [appointments]);

  const calendarCells = useMemo(() => {
    const year = currentMonth.getFullYear();
    const month = currentMonth.getMonth();
    const firstDayWeekday = new Date(year, month, 1).getDay();
    const daysInMonth = new Date(year, month + 1, 0).getDate();

    const cells = [];
    for (let i = 0; i < firstDayWeekday; i += 1) {
      cells.push({ type: "empty", key: `empty-${i}` });
    }
    for (let day = 1; day <= daysInMonth; day += 1) {
      const iso = formatIsoDate(new Date(year, month, day));
      cells.push({
        type: "day",
        key: iso,
        day,
        iso,
        items: appointmentsByDate.get(iso) || [],
      });
    }
    return cells;
  }, [currentMonth, appointmentsByDate]);

  const visibleAppointments = selectedDate
    ? appointmentsByDate.get(selectedDate) || []
    : appointments;

  async function handleConnectGoogle() {
    setBusyAction("connect");
    setError("");
    setNotice("");
    try {
      const data = await fetchGoogleConnectUrl();
      if (data?.auth_url) {
        window.location.href = data.auth_url;
      }
    } catch (err) {
      setError(err.message || "Could not start Google Calendar connection.");
      setBusyAction("");
    }
  }

  async function handleDisconnectGoogle() {
    setBusyAction("disconnect");
    setError("");
    setNotice("");
    try {
      await disconnectGoogleCalendar();
      setNotice("Google Calendar disconnected.");
      await loadCalendarData();
    } catch (err) {
      setError(err.message || "Could not disconnect Google Calendar.");
    } finally {
      setBusyAction("");
    }
  }

  async function handleSyncAll() {
    setBusyAction("sync-all");
    setError("");
    setNotice("");
    try {
      const res = await syncAllAcceptedBookings();
      setNotice(res.message);
      await loadCalendarData();
    } catch (err) {
      showCalendarError(err, "Failed to sync appointments.");
    } finally {
      setBusyAction("");
    }
  }

  async function handleSyncOne(bookingId) {
    setBusyAction(bookingId);
    setError("");
    setNotice("");
    try {
      const res = await syncBookingToGoogleCalendar(bookingId);
      setNotice(res.message);
      await loadCalendarData();
    } catch (err) {
      showCalendarError(err, "Failed to sync appointment.");
    } finally {
      setBusyAction("");
    }
  }

  function shiftMonth(delta) {
    setSelectedDate("");
    setCurrentMonth((prev) => new Date(prev.getFullYear(), prev.getMonth() + delta, 1));
  }

  function goToToday() {
    const now = new Date();
    setSelectedDate("");
    setCurrentMonth(new Date(now.getFullYear(), now.getMonth(), 1));
  }

  return (
    <div className="cal-page">
      <header className="cal-header">
        <div>
          <h1>Personal Appointment Calendar</h1>
          <p>
            Track your KaajShongi appointments and synchronize them with Google Calendar.
          </p>
        </div>
      </header>

      <section className="cal-sync-card" aria-label="Google Calendar integration">
        <div className="cal-sync-card__info">
          <h2>Google Calendar Sync</h2>
          {calStatus?.connected ? (
            <p className="cal-sync-status cal-sync-status--connected">
              Connected as <strong>{calStatus.google_email}</strong> — Accepted bookings sync automatically,
              update on reschedule, and remove on cancellation.
            </p>
          ) : (
            <p className="cal-sync-status">
              Connect your Google Calendar account so accepted appointments automatically appear on your calendar.
            </p>
          )}
          {calStatus && !calStatus.google_configured && (
            <p className="cal-sync-hint">
              Setup note: Set <code>GOOGLE_CLIENT_ID</code> and <code>GOOGLE_CLIENT_SECRET</code> in{" "}
              <code>backend/.env</code> to enable Google OAuth.
            </p>
          )}
        </div>

        <div className="cal-sync-card__actions">
          {calStatus?.connected ? (
            <>
              <button
                type="button"
                className="cal-btn cal-btn--primary"
                disabled={busyAction !== ""}
                onClick={handleSyncAll}
              >
                {busyAction === "sync-all" ? "Syncing..." : "Sync Appointments"}
              </button>
              <button
              type = "button"
              className="cal-btn cal-btn--outline"
              disabled= {busyAction !== ""}
              onClick = {handleDisconnectGoogle}
              >
                {busyAction === "disconnect" ? "Disconnecting..." : "Disconnect"}
              </button>
            </>
          ) : (
            <button
              type="button"
              className="cal-btn cal-btn--primary"
              disabled={busyAction !== "" || (calStatus && !calStatus.google_configured)}
              onClick={handleConnectGoogle}
            >
              {busyAction === "connect" ? "Redirecting..." : "Connect Google Calendar"}
            </button>
          )}
        </div>
      </section>

      {notice && (
        <div className="cal-alert cal-alert--success" role="status" aria-live="polite">
          {notice}
        </div>
      )}
      {error && (
        <div className="cal-alert cal-alert--error" role="alert">
          {error}
        </div>
      )}

      <section className="cal-layout">
        <div className="cal-grid-card">
          <div className="cal-toolbar">
            <h2>{formatMonthHeading(currentMonth)}</h2>
            {/* -- calendar button: Toolbar controls (past toggle + month navigation) */}
            <div className="cal-toolbar__controls">
              <label className="cal-toggle">
                <input
                  type="checkbox"
                  checked={includePast}
                  onChange={(e) => setIncludePast(e.target.checked)}
                />
                <span>Show past dates</span>
              </label>
              <button type="button" className="cal-btn cal-btn--outline" onClick={() => shiftMonth(-1)}>
                Previous
              </button>
              <button type="button" className="cal-btn cal-btn--outline" onClick={goToToday}>
                Today
              </button>
              <button type="button" className="cal-btn cal-btn--outline" onClick={() => shiftMonth(1)}>
                Next
              </button>
            </div>
          </div>

          <div className="cal-weekdays" aria-hidden="true">
            {WEEKDAYS.map((dayName) => (
              <div key={dayName} className="cal-weekday">
                {dayName}
              </div>
            ))}
          </div>

          <div className="cal-days-grid">
            {calendarCells.map((cell) => {
              if (cell.type === "empty") {
                return <div key={cell.key} className="cal-day cal-day--empty" />;
              }

              const isToday = cell.iso === todayIso;
              const isSelected = cell.iso === selectedDate;
              const count = cell.items.length;

              return (
                <button
                  key={cell.key}
                  type="button"
                  className={`cal-day ${isToday ? "is-today" : ""} ${isSelected ? "is-selected" : ""} ${
                    count > 0 ? "has-events" : ""
                  }`}
                  onClick={() => setSelectedDate(isSelected ? "" : cell.iso)}
                  aria-pressed={isSelected}
                >
                  <span className="cal-day__num">{cell.day}</span>
                  {count > 0 && (
                    <span className="cal-day__badge">
                      {count} {count === 1 ? "booking" : "bookings"}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        <div className="cal-list-card">
          <div className="cal-list-card__head">
            <h2>
              {selectedDate
                ? `Appointments on ${formatReadableDate(selectedDate)}`
                : `Appointments in ${formatMonthHeading(currentMonth)}`}
            </h2>
            {selectedDate && (
              <button
                type="button"
                className="cal-btn cal-btn--link"
                onClick={() => setSelectedDate("")}
              >
                Show full month
              </button>
            )}
          </div>

          {loading ? (
            <p className="cal-muted" role="status">Loading appointments...</p>
          ) : visibleAppointments.length === 0 ? (
            <p className="cal-muted">
              {selectedDate
                ? "No appointments scheduled for this date."
                : "No appointments scheduled for this month."}
            </p>
          ) : (
            <ul className="cal-appt-list">
              {visibleAppointments.map((appt) => (
                <li key={appt.booking_id} className="cal-appt-item">
                  <div className="cal-appt-item__top">
                    <span className={`cal-status-pill cal-status-pill--${appt.status}`}>
                      {bookingStatusLabel(appt.status)}
                    </span>
                    {appt.google_synced && (
                      <span className="cal-sync-pill">Synced to Google Calendar</span>
                    )}
                  </div>

                  <h3>
                    {appt.service_names?.length
                      ? appt.service_names.join(", ")
                      : "Service Appointment"}
                  </h3>

                  <p className="cal-appt-meta">
                    <strong>Date:</strong> {formatReadableDate(appt.appointment_date)}
                  </p>
                  <p className="cal-appt-meta">
                    <strong>Time Slot(s):</strong> Slot {appt.slot_numbers.join(", ")} (
                    {formatTime12(appt.start_time)} – {formatTime12(appt.end_time)})
                  </p>
                  <p className="cal-appt-meta">
                    <strong>{appt.counterparty_role === "provider" ? "Provider" : "Customer"}:</strong>{" "}
                    {appt.counterparty_name}
                  </p>
                  <p className="cal-appt-meta">
                    <strong>Location:</strong> {appt.service_address}
                  </p>
                  <p className="cal-appt-meta">
                    <strong>Total:</strong> ৳{appt.total_amount.toFixed(0)}
                  </p>

                  {/* -- calendar button: Per-appointment action buttons */}
                  <div className="cal-appt-actions">
                    <Link
                      to={`${roleBookingBase}/${encodeURIComponent(appt.booking_id)}`}
                      className="cal-btn cal-btn--outline"
                    >
                      View Booking
                    </Link>

                    {calStatus?.connected && appt.google_sync_eligible && !appt.google_synced && (
                      <button
                        type="button"
                        className="cal-btn cal-btn--primary"
                        disabled={busyAction !== ""}
                        onClick={() => handleSyncOne(appt.booking_id)}
                      >
                        {busyAction === appt.booking_id ? "Syncing..." : "Sync to Google"}
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </div>
  );
}
