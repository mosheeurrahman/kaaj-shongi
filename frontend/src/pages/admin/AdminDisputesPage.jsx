import { useCallback } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { AdminRequestStatus, DisputeSummary } from "../../components/admin/AdminDisputeComponents.jsx";
import { DisputeStatus } from "../../components/bookings/BookingStatus.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { getAdminDisputes } from "../../services/adminService.js";
import { disputeStatuses } from "../../utils/adminDisputes.js";
import { formatBookingTime } from "../../utils/bookingFormatting.js";
import "./AdminDisputesPage.css";

export default function AdminDisputesPage() {
  const [params, setParams] = useSearchParams();
  const { search } = useLocation();
  const selection = params.get("status");
  const status = Object.hasOwn(disputeStatuses, selection) ? selection : "";
  const requestedPage = Number(params.get("page"));
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1;
  const load = useCallback((signal) => getAdminDisputes({ status, page, limit: 10 }, signal), [status, page]);
  const request = useBookingRequest(load);
  const disputes = request.data?.disputes ?? [];

  function navigatePage(nextStatus, nextPage) {
    const next = new URLSearchParams();
    if (nextStatus) next.set("status", nextStatus);
    if (nextPage > 1) next.set("page", nextPage);
    setParams(next);
  }

  return (
    <section className="admin-page" aria-labelledby="admin-disputes-title">
      <div className="admin-page__heading">
        <h2 id="admin-disputes-title">Disputes</h2>
      </div>

      <DisputeSummary counts={request.data?.counts} />

      <section className="admin-panel admin-disputes__list" aria-labelledby="admin-dispute-list-heading">
        <div className="admin-page__heading">
          <h3 id="admin-dispute-list-heading">Dispute list</h3>
          <label className="admin-disputes__filter">
            Status
            <select value={status} onChange={(event) => navigatePage(event.target.value, 1)}>
              <option value="">All</option>
              {Object.entries(disputeStatuses).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
        </div>
        <AdminRequestStatus request={request} loading="Loading disputes…" fallback="Could not load disputes." />
        {request.data && disputes.length === 0 && (
          <p className="admin-feedback">{status ? "No disputes match this filter." : "No disputes to show."}</p>
        )}
        {disputes.length > 0 && (
          <div className="admin-disputes__table-wrap">
            <table className="admin-disputes__table" aria-label="Disputes">
              <thead>
                <tr>
                  <th scope="col">Submitted</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="admin-disputes__secondary-column">Last updated</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {disputes.map((item) => (
                  <tr key={item.dispute_id}>
                    <td>
                      <time dateTime={item.created_at}>{formatBookingTime(item.created_at)}</time>
                      {(item.customer_name || item.provider_name) && (
                        <div className="admin-disputes__participants">
                          {[item.customer_name, item.provider_name].filter(Boolean).join(" · ")}
                        </div>
                      )}
                    </td>
                    <td><DisputeStatus status={item.status} /></td>
                    <td className="admin-disputes__secondary-column">
                      <time dateTime={item.updated_at}>{formatBookingTime(item.updated_at)}</time>
                    </td>
                    <td>
                      <Link
                        className="admin-button"
                        to={`/admin/disputes/${encodeURIComponent(item.dispute_id)}`}
                        state={{ listSearch: search }}
                      >
                        View details
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {request.data && (page > 1 || request.data.has_more) && (
          <nav className="admin-disputes__pagination" aria-label="Dispute list pagination">
            <button type="button" className="admin-button" disabled={page <= 1} onClick={() => navigatePage(status, page - 1)}>
              Previous
            </button>
            <span>Page {page}</span>
            <button type="button" className="admin-button" disabled={!request.data.has_more} onClick={() => navigatePage(status, page + 1)}>
              Next
            </button>
          </nav>
        )}
      </section>
    </section>
  );
}
