import { useState } from "react";
import { createAuthSession } from "../services/authSession.js";
import { AuthContext } from "./useAuth.js";

export function AuthProvider({ children }) {
  const [auth, setAuth] = useState({ status: "unauthenticated", user: null });
  const [actions] = useState(() => createAuthSession(setAuth));

  return <AuthContext value={{ ...auth, ...actions }}>{children}</AuthContext>;
}
