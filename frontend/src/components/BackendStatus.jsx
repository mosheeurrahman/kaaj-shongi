import useBackendHealth from "../hooks/useBackendHealth.js";

const statusMessages = {
  checking: "Checking backend connection...",
  online: "Backend is running",
  offline: "Backend is unavailable",
  degraded: "Backend connection is degraded",
};

const dateFormatter = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "medium",
});

export default function BackendStatus() {
  const { status, lastChecked, refresh } = useBackendHealth();
  const isChecking = status === "checking";

  return (
    <section className="backend-card" aria-labelledby="backend-title">
      <h2 id="backend-title">Backend connectivity</h2>
      <div className="status-summary" role="status" aria-atomic="true">
        <span className={`status-indicator status-indicator--${status}`} aria-hidden="true" />
        <span>{statusMessages[status]}</span>
      </div>
      <div className="backend-actions">
        <p className="last-checked">
          Last checked{" "}
          {lastChecked ? (
            <time dateTime={lastChecked.toISOString()}>
              {dateFormatter.format(lastChecked)}
            </time>
          ) : (
            <span>Pending</span>
          )}
        </p>
        <button
          className="refresh-button"
          type="button"
          aria-disabled={isChecking}
          onClick={refresh}
        >
          Refresh
        </button>
      </div>
    </section>
  );
}
