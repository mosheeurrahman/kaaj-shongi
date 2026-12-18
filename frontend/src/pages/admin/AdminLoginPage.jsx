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
      <div className="login-image admin-login__image" aria-hidden="true" />
      <section className="login-form-section" aria-labelledby="admin-login-title">
        <div className="login-form-container">
          <img className="admin-login__logo" src={`${import.meta.env.BASE_URL}KaajShongi_logo.png`} alt="KaajShongi" />
          <h1 id="admin-login-title">Admin Login</h1>
          <form onSubmit={handleSubmit}>
            <label htmlFor="admin-email">Email Address</label>
            <input id="admin-email" name="email" type="email" autoComplete="username" maxLength={255} required disabled={loading} />

            <label htmlFor="admin-password">Password</label>
            <div className="admin-login__password">
              <input
                id="admin-password" name="password" type={visible ? "text" : "password"}
                autoComplete="current-password" required maxLength={128} disabled={loading}
              />
              <button
                type="button" onClick={() => setVisible((current) => !current)}
                aria-controls="admin-password" aria-label={visible ? "Hide password" : "Show password"}
              >
                {visible ? "Hide" : "Show"}
              </button>
            </div>

            {error && <p className="form-error" role="alert">{error}</p>}
            <button type="submit" disabled={loading}>{loading ? "Signing In…" : "Sign In"}</button>
          </form>
        </div>
      </section>
    </main>
  );
}
