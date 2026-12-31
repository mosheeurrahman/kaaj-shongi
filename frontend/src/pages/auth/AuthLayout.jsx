import { useState } from "react";
import { preload } from "react-dom";
import { Link } from "react-router-dom";
import "./AuthPages.css";

const customerPhoto = "/login-customer.webp";
const providerPhoto = "/login-provider.webp";

export default function AuthLayout({ role, onRoleChange, pending, signup = false, children }) {
  const [providerReady, setProviderReady] = useState(false);
  preload(customerPhoto, { as: "image", fetchPriority: "high" });
  preload(providerPhoto, { as: "image" });

  return (
    <main className="member-auth" data-role={role}>
      <div className="member-auth__scene" aria-hidden="true">
        <img className="member-auth__customer" src={customerPhoto} alt="" fetchPriority="high" />
        <img className="member-auth__provider" src={providerPhoto} alt=""
          data-ready={providerReady} onLoad={() => setProviderReady(true)} />
      </div>

      <section className="member-auth__panel" aria-labelledby="auth-title">
        {!signup && <Link className="member-auth__about" to="/about">About Us</Link>}
        <div className={signup ? "member-auth__content member-auth__content--signup" : "member-auth__content"}>
          <img className="member-auth__logo" src="/KaajShongi_logo.png" alt="KaajShongi" width="1448" height="1086" />
          <h1 id="auth-title">{signup ? "Create your account" : "Welcome back"}</h1>
          <p className="member-auth__subtitle">
            {signup ? "Choose how you’ll use KaajShongi." : "Sign in to continue to KaajShongi."}
          </p>

          <div className="member-auth__roles" role="group" aria-label="Account type">
            <button type="button" disabled={pending} aria-pressed={role === "customer"} onClick={() => onRoleChange("customer")}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <circle cx="12" cy="7.5" r="4" />
                <path d="M4.5 21v-1.5a6 6 0 0 1 6-6h3a6 6 0 0 1 6 6V21" />
              </svg>
              Customer
            </button>
            <button type="button" disabled={pending} aria-pressed={role === "provider"} onClick={() => onRoleChange("provider")}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <rect x="2" y="7" width="20" height="14" rx="2" />
                <path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M2 12a26 26 0 0 0 20 0M12 13v3" />
              </svg>
              Provider
            </button>
          </div>

          {children}

          <p className="member-auth__link">
            {signup ? <>Already have an account? <Link to="/login">Sign in</Link></>
              : <>Don’t have an account? <Link to="/signup">Sign up</Link></>}
          </p>
        </div>
      </section>
    </main>
  );
}
