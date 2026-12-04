import { useEffect, useState } from "react";
import ProviderProfileEditor from "../components/ProviderProfileEditor.jsx";
import ProviderServices from "../components/ProviderServices.jsx";
import PageLink from "../components/PageLink.jsx";
import { apiRequest } from "../services/api.js";
import { homeFor, pageAfterSignIn } from "../utils/pages.js";
import AuthForm from "./AuthForm.jsx";
import { useAuth } from "./useAuth.js";

const customerNav = [
  ["/", "Home", "home"],
  ["/search", "Search", "search"],
  ["/bookings", "My Bookings", "bookings"],
];
const providerNav = [
  ["/dashboard", "Dashboard", "dashboard"],
  ["/account/profile", "My Profile", "profile"],
  ["/account/services", "My Services", "inventory"],
  ["/account/portfolio", "My Portfolio", "portfolio"],
  ["/account/booking-requests", "Booking Requests", "requests"],
];

export default function AccountAccess({
  page, location, navigate, categories, categoryStatus, retryCategories,
  recoveryPath, children,
}) {
  const { user, status, logout } = useAuth();
  const [role, setRole] = useState("customer");
  const [accountName, setAccountName] = useState(null);
  const [providerName, setProviderName] = useState(null);
  const [signingOut, setSigningOut] = useState(false);
  const [signOutError, setSignOutError] = useState("");
  const sessionId = user?.session_id;
  const savedName = accountName?.sessionId === sessionId ? accountName?.name : null;
  const isProvider = user?.role === "provider";
  const providerId = isProvider && !savedName ? user.user_id : null;
  const displayName = savedName || (providerName?.sessionId === sessionId ? providerName?.name : null);
  const roleLabel = isProvider ? "Provider" : "Customer";
  const authPage = page.name === "login" || page.name === "signup";
  const home = homeFor(user?.role);
  const portfolioServiceId = new URLSearchParams(location.search).get("service_id");

  useEffect(() => {
    if (!providerId) return;
    const controller = new AbortController();

    async function loadProviderName() {
      try {
        const profile = await apiRequest(`/api/marketplace/providers/${encodeURIComponent(providerId)}`, {
          signal: controller.signal,
          cache: "no-store",
        });
        if (!controller.signal.aborted && profile?.id === providerId && typeof profile.name === "string") {
          setProviderName({ sessionId, name: profile.name });
        }
      } catch {
        // The account role is still shown if the public profile is unavailable.
      }
    }

    void loadProviderName();
    return () => controller.abort();
  }, [providerId, sessionId]);

  function openAuth(mode) {
    setSignOutError("");
    const directPath = location.pathname === "/" || authPage ? undefined : location.pathname + location.search;
    navigate(`/${mode}`, { returnTo: location.state?.returnTo ?? directPath });
  }

  function finishAuthentication(account, name) {
    setAccountName(name ? { sessionId: account.session_id, name } : null);
    navigate(pageAfterSignIn(location.state?.returnTo, account.role), { replace: true });
  }

  function saveProfileName(name) {
    setAccountName({ sessionId, name });
  }

  async function signOut() {
    setSigningOut(true);
    setSignOutError("");
    setAccountName(null);
    setProviderName(null);
    navigate("/", { replace: true, returnTo: recoveryPath });
    try {
      await logout();
    } catch {
      setSignOutError("Signed out on this page, but the server couldn’t confirm logout.");
    } finally {
      setSigningOut(false);
    }
  }

  const brand = (
    <PageLink to={home} navigate={navigate} className="workspace-brand">
      <img src={`${import.meta.env.BASE_URL}KaajShongi_icon.png`} alt="" width="42" height="42" />
      <span>KaajShongi</span>
    </PageLink>
  );

  return (
    <div className={user ? "workspace" : "entry-shell"}>
      {user && (
        <aside className="workspace-sidebar">
          {brand}
          <nav className="workspace-nav" aria-label="Main navigation">
            {(isProvider ? providerNav : customerNav).map(([path, label, name]) => (
              <PageLink
                key={path}
                to={path}
                navigate={navigate}
                aria-current={page.name === name || (name === "bookings" && page.name === "bookingDetails") ? "page" : undefined}
              >
                {label}
              </PageLink>
            ))}
          </nav>
          <div className="workspace-account" aria-label="Account">
            <span className="account-identity" role="status">
              <strong>{displayName || `${roleLabel} account`}</strong>
              {displayName && <span>{roleLabel}</span>}
            </span>
            <button className="refresh-button workspace-logout" type="button" onClick={signOut} disabled={signingOut}>Logout</button>
          </div>
        </aside>
      )}
      <main className={user ? "workspace-main" : "entry-main"}>
        {!user && (
          authPage ? (
            <div className="entry-auth">
              {brand}
              <AuthForm
                key={page.name}
                mode={page.name}
                role={role}
                onRoleChange={setRole}
                onSwitchMode={() => openAuth(page.name === "login" ? "signup" : "login")}
                onSuccess={finishAuthentication}
                onClose={() => navigate("/", { returnTo: location.state?.returnTo })}
              />
            </div>
          ) : (
            <section className="entry-landing" aria-labelledby="welcome-title">
              <img className="entry-logo" src={`${import.meta.env.BASE_URL}KaajShongi_logo.png`} alt="KaajShongi" width="1536" height="1024" />
              <h1 id="welcome-title">Welcome to <span>KaajShongi</span></h1>
              <p>Connecting you with trusted service professionals.</p>
              <nav className="entry-actions" aria-label="Account">
                <button className="refresh-button service-search-button" type="button"
                  onClick={() => openAuth("login")} disabled={status === "authenticating" || signingOut}>Log in</button>
                <button className="refresh-button" type="button"
                  onClick={() => openAuth("signup")} disabled={status === "authenticating" || signingOut}>Sign up</button>
              </nav>
              {signOutError && <p className="account-error" role="alert">{signOutError}</p>}
            </section>
          )
        )}
        {isProvider && page.name === "profile" && (
          <ProviderProfileEditor key={sessionId} visible providerId={user.user_id} onSaved={saveProfileName} />
        )}
        {isProvider && (page.name === "inventory" || page.name === "portfolio") && (
          <ProviderServices
            key={`${sessionId}-${page.name}-${portfolioServiceId ?? ""}`}
            visible
            portfolioOnly={page.name === "portfolio"}
            portfolioServiceId={portfolioServiceId}
            categories={categories}
            categoryStatus={categoryStatus}
            retryCategories={retryCategories}
            onOpenPortfolio={(id) => navigate(`/account/portfolio?service_id=${encodeURIComponent(id)}`)}
          />
        )}
        {children}
      </main>
    </div>
  );
}
