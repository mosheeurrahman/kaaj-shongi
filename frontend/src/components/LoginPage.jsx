
import { useState } from "react";
import { loginAccount } from "../services/api";
import "./LoginPage.css";

export default function LoginPage() {
  const [userType, setUserType] = useState("customer");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleLogin(e) {
    e.preventDefault();

    setError("");

    const formData = new FormData(e.currentTarget);

    const data = {
      email: formData.get("email"),
      password: formData.get("password"),
    };

    try {
      setLoading(true);

      const result = await loginAccount(userType, data);

      sessionStorage.setItem("access_token", result.access_token);
      sessionStorage.setItem("refresh_token", result.refresh_token);

      // Keep the next page blank for now.
      window.location.href = "/dashboard";
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-image">
        <div className="login-image-text">
          <h1>
            Good help.
            <br />
            Better everyday
            <br />
            living.
            <br />
            <span className="image-underline"></span>
          </h1>

          <p>
            Find trusted professionals
            <br />
            for your home and everyday needs.
          </p>
        </div>
      </section>

      <section className="login-form-section">
        <div className="login-form-container">
          <p className="top-signup">
            Don't have an account? <a href="/signup">Sign Up</a>
          </p>

          <h2>Welcome Back!</h2>

          <p className="login-subtitle">
            Sign in to continue to KaajShongi
          </p>

          <div className="user-type-toggle">
            <button
              type="button"
              className={userType === "customer" ? "active" : ""}
              onClick={() => {
                setUserType("customer");
                setError("");
              }}
            >
              Customer
            </button>

            <button
              type="button"
              className={userType === "provider" ? "active" : ""}
              onClick={() => {
                setUserType("provider");
                setError("");
              }}
            >
              Provider
            </button>
          </div>

          <form onSubmit={handleLogin}>
            <label htmlFor="email">Email Address</label>
            <input
              id="email"
              name="email"
              type="email"
              placeholder="Email address"
              required
            />

            <label htmlFor="password">Password</label>
            <input
              id="password"
              name="password"
              type="password"
              placeholder="Password"
              required
            />

            <div className="login-options">
              <label className="remember-option">
                <input type="checkbox" />
                Remember me
              </label>
            </div>

            {error && <p className="form-error">{error}</p>}

            <button type="submit" disabled={loading}>
              {loading ? "Signing In..." : "Sign In →"}
            </button>
          </form>

          <p className="signup-link">
            Don't have an account? <a href="/signup">Sign Up</a>
          </p>
        </div>
      </section>
    </main>
  );
}
