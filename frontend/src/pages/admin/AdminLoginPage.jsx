import { useRef, useState } from "react";
import { useAdminAuth } from "../../context/AdminAuthContext.js";
import "../auth/AuthPages.css";
import "./AdminLoginPage.css";

export default function AdminLoginPage() {
  const { login } = useAdminAuth();
  const pending = useRef(false);
  const [visible, setVisible] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();
    if (pending.current) return;
    const form = new FormData(event.currentTarget);
    const credentials = { email: form.get("email").trim(), password: form.get("password") };
    pending.current = true;
    setLoading(true);
    setError("");
    try {
      await login(credentials);
    } catch (failure) {
      setError(failure.status === 401 || failure.status === 403
        ? "Invalid admin email or password."
        : failure.status === 422
          ? "Check the email address and password and try again."
          : "Could not sign in. Check your connection and try again.");
    } finally {
      pending.current = false;
      setLoading(false);
    }
  }

  return (
    <main className="login-page admin-login">
      <header className="admin-login__brand">
        <img className="admin-login__logo" src={`${import.meta.env.BASE_URL}KaajShongi_logo.png`} alt="KaajShongi" />
        <div className="admin-login__shield" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="32" height="32">
            <path d="M12 2 3.5 5.5V11c0 5.4 4.2 9.2 8.5 11 4.3-1.8 8.5-5.6 8.5-11V5.5Z" />
            <path d="m8.5 11.5 2.5 2.5 4.5-5" />
          </svg>
        </div>
        <h1>Administration Portal</h1>
      </header>
      <section className="login-form-section" aria-labelledby="admin-login-title">
        <div className="login-form-container">
          <h2 id="admin-login-title">Sign in</h2>
          <p>Use your administrator account to continue.</p>
          <form onSubmit={handleSubmit}>
            <label htmlFor="admin-email">Email address</label>
            <input
              id="admin-email" name="email" type="email" autoComplete="username"
              placeholder="Email address" maxLength={255} required disabled={loading}
            />

            <label htmlFor="admin-password">Password</label>
            <div className="admin-login__password">
              <input
                id="admin-password" name="password" type={visible ? "text" : "password"}
                autoComplete="current-password" placeholder="Password" required maxLength={128} disabled={loading}
              />
              <button
                type="button" onClick={() => setVisible((current) => !current)}
                aria-controls="admin-password" aria-label={visible ? "Hide password" : "Show password"}
              >
                <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
                  <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" />
                  <circle cx="12" cy="12" r="3" />
                  {visible && <path d="M3 3 21 21" />}
                </svg>
              </button>
            </div>

            {error && <p className="form-error" role="alert">{error}</p>}
            <button type="submit" disabled={loading}>{loading ? "Signing in…" : "Sign in"}</button>
          </form>
        </div>
      </section>
    </main>
  );
}
