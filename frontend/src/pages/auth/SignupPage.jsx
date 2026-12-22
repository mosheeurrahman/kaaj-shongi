import { useState } from "react";
import { useAuth } from "../../hooks/useAuth.js";
import LocationField from "../../components/discovery/LocationField.jsx";
import { hasLocation } from "../../utils/location.js";
import AuthLayout from "./AuthLayout.jsx";

export default function SignupPage() {
  const { signup } = useAuth();
  const [userType, setUserType] = useState("customer");
  const [error, setError] = useState("");
  const [location, setLocation] = useState(null);
  const [loading, setLoading] = useState(false);

  async function handleSignup(e) {
    e.preventDefault();
    if (loading) return;

    setError("");

    const formData = new FormData(e.currentTarget);

    const password = formData.get("password");
    const confirmPassword = formData.get("confirm-password");

    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    if (!hasLocation(location)) {
      setError("Select and confirm your location before creating an account.");
      return;
    }

    const data = {
      name: formData.get("name"),
      email: formData.get("email"),
      password: password,
      phone_no: formData.get("phone_no") || null,
      ...location,
    };

    if (userType === "provider") {
      data.bio = formData.get("bio") || null;
    }

    try {
      setLoading(true);

      await signup(userType, data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthLayout signup role={userType} pending={loading} onRoleChange={(role) => {
      if (role !== userType) { setUserType(role); setLocation(null); setError(""); }
    }}>
      <form onSubmit={handleSignup}>
        <label htmlFor="name">Full name
          <input id="name" name="name" type="text" autoComplete="name" placeholder="Enter your full name" maxLength={100} required />
        </label>
        <label htmlFor="signup-email">Email address
          <input id="signup-email" name="email" type="email" autoComplete="email" placeholder="Enter your email" required />
        </label>
        <div className="member-auth__pair">
          <label htmlFor="signup-password">Password
            <input id="signup-password" name="password" type="password" autoComplete="new-password"
              placeholder="Create a password" minLength={8} maxLength={128} required />
          </label>
          <label htmlFor="confirm-password">Confirm password
            <input id="confirm-password" name="confirm-password" type="password" autoComplete="new-password"
              placeholder="Confirm password" minLength={8} maxLength={128} required />
          </label>
        </div>
        <div className="member-auth__pair">
          <label htmlFor="phone">Phone number (optional)
            <input id="phone" name="phone_no" type="tel" autoComplete="tel" placeholder="Phone number" maxLength={25} />
          </label>
          <LocationField value={location} disabled={loading} business={userType === "provider"}
            onChange={(point) => { setLocation(point); setError(""); }} />
        </div>
        <div className="member-auth__bio" inert={userType !== "provider"}>
          <label htmlFor="bio">About you (optional)
            <textarea id="bio" name="bio" rows={2} disabled={userType !== "provider"}
              placeholder="Tell us about your services and experience" />
          </label>
        </div>
        {error && <p role="alert">{error}</p>}
        <button type="submit" disabled={loading}>
          {loading ? "Creating account…" : "Create account"}
        </button>
      </form>
    </AuthLayout>
  );
}
