import { Link } from "react-router-dom";
import { AdminRequestStatus, DisputeSummary } from "../../components/admin/AdminDisputeComponents.jsx";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { getAdminDisputes } from "../../services/adminService.js";
import "./AdminDashboardPage.css";

const loadSummary = (signal) => getAdminDisputes({ limit: 1 }, signal);

export default function AdminDashboardPage() {
  const request = useBookingRequest(loadSummary);

  return (
    <section className="admin-page admin-dashboard" aria-labelledby="admin-dashboard-title">
      <div className="admin-page__heading">
        <h2 id="admin-dashboard-title">Dashboard</h2>
        <Link className="admin-button admin-button--primary" to="/admin/disputes">Manage disputes</Link>
      </div>
      <AdminRequestStatus request={request} loading="Loading dispute counts…" fallback="Could not load dispute counts." />
      {request.data && (
        <section className="admin-panel admin-dashboard__overview" aria-labelledby="admin-overview-title">
          <h3 id="admin-overview-title">Dispute overview</h3>
          <DisputeSummary counts={request.data.counts} />
        </section>
      )}
    </section>
  );
}
