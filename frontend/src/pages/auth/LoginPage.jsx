import { useState } from "react";
import { useAuth } from "../../hooks/useAuth.js";
import AuthLayout from "./AuthLayout.jsx";

export default function LoginPage() {
  const { login } = useAuth();
  const [userType, setUserType] = useState("customer");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleLogin(e) {
    e.preventDefault();
    if (loading) return;

    setError("");

    const formData = new FormData(e.currentTarget);

    const data = {
      email: formData.get("email"),
      password: formData.get("password"),
    };

    try {
      setLoading(true);

      await login(userType, data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function selectRole(role) {
    setUserType(role);
    setError("");
  }

  return (
    <AuthLayout role={userType} pending={loading} onRoleChange={selectRole}>
      <form onSubmit={handleLogin}>
        <label htmlFor="email">Email address
          <input id="email" name="email" type="email" autoComplete="username" placeholder="Email address" required />
        </label>
        <label htmlFor="password">Password
          <input id="password" name="password" type="password" autoComplete="current-password" placeholder="Password" required />
        </label>
        <label className="member-auth__remember">
          <input type="checkbox" />
          Remember me
        </label>
        {error && <p role="alert">{error}</p>}
        <button type="submit" disabled={loading}>
          {loading ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </AuthLayout>
  );
}
