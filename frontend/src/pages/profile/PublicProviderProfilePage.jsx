/* Feature 1.4: Service Search & Discovery — Member 4 (Fuad) */

import { formatBookingAmount } from "../../utils/bookingFormatting.js";
import { refreshMarketplace } from "../../utils/marketplaceRefresh.js";
import VerifiedBadge from "../../components/VerifiedBadge.jsx";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getJson } from "../../services/api.js";
import "./PublicProviderProfilePage.css";

export default function PublicProviderProfilePage() {
  const { providerId } = useParams();
  const navigate = useNavigate();

  const [profile, setProfile] = useState(null);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function loadProfile(refreshing = false) {
      if (!refreshing) setStatus("loading");
      setError("");
      try {
        const data = await getJson(`/api/marketplace/providers/${encodeURIComponent(providerId)}`, {
          signal: controller.signal,
        });
        setProfile(data);
        setStatus("loaded");
      } catch (err) {
        if (err.name !== "AbortError") {
          setError(err.message || "Could not load provider profile.");
          setStatus("error");
        }
      }
    }

    const stop = refreshMarketplace(loadProfile);
    return () => {
      stop();
      controller.abort();
    };
  }, [providerId]);

  const initials = profile?.name
    ? profile.name
        .split(" ")
        .filter(Boolean)
        .slice(0, 2)
        .map((p) => p[0].toUpperCase())
        .join("")
    : "P";

  const hasImage =
    profile?.profile_pic_path?.startsWith("https://") ||
    profile?.profile_pic_path?.startsWith("http://");

  return (
    <div className="ppp-page">
      <div>
        <button type="button" className="ppp-back-btn" onClick={() => navigate(-1)}>
          ← Back
        </button>
      </div>

      {status === "loading" && <p className="ppp-status" role="status">Loading provider profile...</p>}
      {status === "error" && <p className="ppp-error" role="alert">{error}</p>}

      {status === "loaded" && profile && (
        <>
          <section className="ppp-header-card">
            {hasImage ? (
              <img src={profile.profile_pic_path} alt={profile.name} className="ppp-avatar-img" />
            ) : (
              <div className="ppp-avatar" aria-hidden="true">
                {initials}
              </div>
            )}
            <div className="ppp-info">
              <h1>{profile.name}{profile.is_verified && <VerifiedBadge />}</h1>
              <p className="ppp-bio">{profile.bio || "Trusted local service provider on KaajShongi."}</p>
              <dl className="ppp-meta">
                <div>
                  <dt>Email</dt>
                  <dd>{profile.email}</dd>
                </div>
                {profile.phone_no && (
                  <div>
                    <dt>Phone</dt>
                    <dd>{profile.phone_no}</dd>
                  </div>
                )}
                {profile.address && (
                  <div>
                    <dt>Location</dt>
                    <dd>{profile.address}</dd>
                  </div>
                )}
              </dl>
            </div>
          </section>

          <section className="ppp-services">
            <h2>Services offered ({profile.services?.length || 0})</h2>
            {!profile.services?.length ? (
              <p className="ppp-status">No active services listed by this provider yet.</p>
            ) : (
              <ul className="ppp-grid">
                {profile.services.map((svc) => (
                  <li key={svc.service_id} className="ppp-service-card">
                    <div className="ppp-service-top">
                      <span className="ppp-badge">{svc.category_name}</span>
                      <span className="ppp-price">{formatBookingAmount(svc.price)}</span>
                    </div>
                    <h3>{svc.service_name}</h3>
                    <p className="ppp-desc">{svc.description || "No description provided."}</p>
                    {svc.included_details && (
                      <p className="ppp-detail">
                        <strong>Included:</strong> {svc.included_details}
                      </p>
                    )}
                    {svc.excluded_details && (
                      <p className="ppp-detail">
                        <strong>Excluded:</strong> {svc.excluded_details}
                      </p>
                    )}
                    <div className="ppp-card-footer">
                      <Link
                        to={`/customer/services/${encodeURIComponent(svc.service_id)}`}
                        className="ppp-primary-link"
                      >
                        View service &amp; book
                      </Link>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}
