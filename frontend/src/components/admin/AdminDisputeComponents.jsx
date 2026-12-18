import { disputeStatuses } from "../../utils/adminDisputes.js";

const countLabels = { total: "Total Disputes", ...disputeStatuses };

export function DisputeSummary({ counts }) {
  if (!counts) return null;

  return (
    <dl className="admin-summary" aria-label="Dispute counts">
      {Object.entries(countLabels).map(([key, label]) => (
        <div key={key} className="admin-summary__card" data-stat={key}>
          <dt>{label}</dt>
          <dd>{counts[key] ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}

export function AdminRequestStatus({ request, loading, fallback }) {
  if (request.isLoading) return <p role="status" className="admin-feedback">{loading}</p>;
  if (!request.error) return null;

  const messages = {
    401: "Your admin session has expired. Sign in again to continue.",
    403: "You do not have access to this dispute information.",
    404: "This dispute could not be found.",
    422: "This dispute request is invalid.",
  };
  const message = messages[request.error.status];

  return (
    <div className="admin-feedback admin-feedback--error">
      <p role="alert">{message ?? fallback}</p>
      {!message && <button className="admin-button" type="button" onClick={request.retry}>Try again</button>}
    </div>
  );
}
