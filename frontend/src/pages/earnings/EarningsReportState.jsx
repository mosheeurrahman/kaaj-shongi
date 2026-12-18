export function EarningsError({ error, fallback, onRetry }) {
  const terms = {
    401: "Your session has ended. Sign in again to view earnings.",
    403: "You don’t have access to these earnings.",
    404: "This earnings record could not be found.",
  };
  return (
    <div className="earnings-state earnings-state--error">
      <p role="alert">{terms[error.status] ?? fallback}</p>
      {onRetry && !terms[error.status] && (
        <button type="button" className="earnings-button" onClick={onRetry}>Retry</button>
      )}
    </div>
  );
}

export function EarningsReportState({ request, label, children }) {
  if (request.isLoading) return <p className="earnings-state" role="status">Loading {label}…</p>;
  if (request.error) {
    return <EarningsError error={request.error} fallback={`Could not load ${label}.`} onRetry={request.retry} />;
  }
  return request.data ? children(request.data) : null;
}
