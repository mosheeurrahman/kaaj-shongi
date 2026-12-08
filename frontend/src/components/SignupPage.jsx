
import { useState } from "react";
import { signupAccount } from "../services/api";
import "./LoginPage.css";

export default function SignupPage() {
  const [userType, setUserType] = useState("customer");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSignup(e) {
    e.preventDefault();

    setError("");
    setSuccess("");

    const formData = new FormData(e.currentTarget);

    const password = formData.get("password");
    const confirmPassword = formData.get("confirm-password");

    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    const data = {
      name: formData.get("name"),
      email: formData.get("email"),
      password: password,
      phone_no: formData.get("phone_no") || null,
      address: formData.get("address") || null,
    };

    if (userType === "provider") {
      data.bio = formData.get("bio") || null;
    }

    try {
      setLoading(true);

      const result = await signupAccount(userType, data);

      sessionStorage.setItem("access_token", result.access_token);
      sessionStorage.setItem("refresh_token", result.refresh_token);

      setSuccess("Your account has been created successfully!");
      e.currentTarget.reset();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-image signup-image">
        <div className="login-image-text">
          <h1>
            Skilled people.
            <br />
            Stronger homes.
          </h1>

          <p>
            Join KaajShongi and
            <br />
            get the right help, or offer
            <br />
            your services.
            <br />
            <span className="image-underline"></span>
          </p>
        </div>
      </section>

      <section className="login-form-section">
        <div className="login-form-container">
          <p className="top-signup">
            Already have an account? <a href="/login">Sign In</a>
          </p>

          <h2>Create Account</h2>

          <p className="login-subtitle">
            Join KaajShongi today
          </p>

          <div className="user-type-toggle">
            <button
              type="button"
              className={userType === "customer" ? "active" : ""}
              onClick={() => setUserType("customer")}
            >
              Customer
            </button>

            <button
              type="button"
              className={userType === "provider" ? "active" : ""}
              onClick={() => setUserType("provider")}
            >
              Provider
            </button>
          </div>

          <form onSubmit={handleSignup}>
            <label htmlFor="name">Full Name</label>
            <input
              id="name"
              name="name"
              type="text"
              placeholder="Enter your full name"
              maxLength={100}
              required
            />

            <label htmlFor="signup-email">Email Address</label>
            <input
              id="signup-email"
              name="email"
              type="email"
              placeholder="Enter your email"
              required
            />

            <label htmlFor="signup-password">Password</label>
            <input
              id="signup-password"
              name="password"
              type="password"
              placeholder="Create a password"
              minLength={8}
              maxLength={128}
              required
            />

            <label htmlFor="confirm-password">Confirm Password</label>
            <input
              id="confirm-password"
              name="confirm-password"
              type="password"
              placeholder="Confirm your password"
              minLength={8}
              maxLength={128}
              required
            />

            <label htmlFor="phone">Phone Number (Optional)</label>
            <input
              id="phone"
              name="phone_no"
              type="tel"
              placeholder="Enter your phone number"
              maxLength={25}
            />

            <label htmlFor="address">Address (Optional)</label>
            <input
              id="address"
              name="address"
              type="text"
              placeholder="Enter your address"
            />

            {userType === "provider" && (
              <>
                <label htmlFor="bio">About You (Optional)</label>
                <textarea
                  id="bio"
                  name="bio"
                  placeholder="Tell us about your services and experience"
                  rows={3}
                />
              </>
            )}

            {error && <p className="form-error">{error}</p>}
            {success && <p className="form-success">{success}</p>}

            <button type="submit" disabled={loading}>
              {loading ? "Creating Account..." : "Create Account →"}
            </button>
          </form>

          <p className="signup-link">
            Already have an account? <a href="/login">Sign In</a>
          </p>
        </div>
      </section>
    </main>
  );
}
