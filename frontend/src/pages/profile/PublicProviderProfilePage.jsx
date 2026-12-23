import { formatBookingAmount } from "../../utils/bookingFormatting.js";
import { refreshMarketplace } from "../../utils/marketplaceRefresh.js";
import VerifiedBadge from "../../components/VerifiedBadge.jsx";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getProviderProfile } from "../../services/marketplaceService.js";
import "./PublicProviderProfilePage.css";

export default function PublicProviderProfilePage() {
  const { providerId } = useParams();
  return <ProviderProfile key={providerId} providerId={providerId} />;
}

function ProviderProfile({ providerId }) {
  const navigate = useNavigate();
  const [selected, setSelected] = useState([]);


  const [profile, setProfile] = useState(null);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function loadProfile(refreshing = false) {
      if (!refreshing) setStatus("loading");
      setError("");
      try {
        const data = await getProviderProfile(providerId, controller.signal);
        if (controller.signal.aborted) return;
        setSelected((ids) => ids.filter((id) => data.services.some((item) => item.service_id === id)));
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

  function toggleService(id) {
    setSelected((ids) => ids.includes(id) ? ids.filter((item) => item !== id) : [...ids, id]);
  }

  function proceed() {
    if (!selected.length) return;
    const params = new URLSearchParams({ provider: profile.id });
    for (const id of selected.slice(1)) params.append("service", id);
    navigate(`/customer/services/${selected[0]}/book?${params}`);
  }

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
              {profile.average_rating > 0 && <strong>★ {profile.average_rating.toFixed(2)}</strong>}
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
            <div className="ppp-selection">
              <strong aria-live="polite">{selected.length} selected</strong>
              <button className="ppp-primary-link" type="button" onClick={proceed} disabled={!selected.length}>
                Proceed to Booking
              </button>
            </div>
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
                    <label className="ppp-select">
                      <input type="checkbox" checked={selected.includes(svc.service_id)}
                        onChange={() => toggleService(svc.service_id)} aria-label={`Select ${svc.service_name}`} />
                      Select service
                    </label>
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
