import { useCallback, useEffect, useRef, useState } from "react";
import { loginAccount, logoutAccount, refreshAccount, signupAccount } from "../services/authService.js";
import { AuthContext } from "./AuthContext.js";

function readAccessSession(accessToken) {
  try {
    const parts = accessToken?.split(".");
    if (parts?.length !== 3 || parts.some((part) => !part)) return null;

    // These claims guide frontend navigation. FastAPI verifies tokens and sessions.
    const claims = JSON.parse(atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")));
    const expiresAt = claims.exp * 1000;
    if (
      claims.type !== "access" ||
      typeof claims.sub !== "string" || !claims.sub ||
      !["customer", "provider"].includes(claims.role) ||
      typeof claims.exp !== "number" || !Number.isFinite(expiresAt) ||
      expiresAt <= Date.now()
    ) {
      return null;
    }

    const name = typeof claims.name === "string" ? claims.name : undefined;
    return { account: { id: claims.sub, role: claims.role, name }, expiresAt, accessToken };
  } catch {
    return null;
  }
}

function restoreSession() {
  try {
    return readAccessSession(sessionStorage.getItem("access_token"));
  } catch {
    return null;
  }
}

export default function AuthProvider({ children }) {
  const [session, setSession] = useState(undefined);
  const renewing = useRef(null);
  const loggingOut = useRef(false);

  const storeSession = useCallback((tokens) => {
    const nextSession = readAccessSession(tokens?.access_token);
    if (!nextSession || typeof tokens.refresh_token !== "string" || !tokens.refresh_token) {
      throw new Error("Invalid authentication response. Please try again.");
    }
    sessionStorage.setItem("refresh_token", tokens.refresh_token);
    sessionStorage.setItem("access_token", tokens.access_token);
    setSession(nextSession);
  }, []);

  const renewAccessSession = useCallback(() => {
    if (loggingOut.current) return;
    const refreshToken = sessionStorage.getItem("refresh_token");
    if (!refreshToken) return;
    if (renewing.current?.token === refreshToken) return renewing.current.promise;

    const promise = refreshAccount(refreshToken).then((tokens) => {
      if (sessionStorage.getItem("refresh_token") === refreshToken) storeSession(tokens);
    }).catch((error) => {
      if (error.status === 401 && sessionStorage.getItem("refresh_token") === refreshToken) {
        sessionStorage.removeItem("access_token");
        sessionStorage.removeItem("refresh_token");
        setSession(null);
      }
    }).finally(() => {
      if (renewing.current?.promise === promise) renewing.current = null;
    });

    renewing.current = { token: refreshToken, promise };
    return promise;
  }, [storeSession]);

  useEffect(() => {
    // Wait to read browser storage before route guards make their first decision.
    // oxlint-disable-next-line react/set-state-in-effect
    setSession(restoreSession());

    function handlePageShow(event) {
      if (event.persisted) setSession(restoreSession());
    }

    window.addEventListener("pageshow", handlePageShow);
    return () => window.removeEventListener("pageshow", handlePageShow);
  }, []);

  useEffect(() => {
    if (!session) return;

    const timeout = window.setTimeout(
      () => setSession((current) => (current === session ? null : current)),
      Math.max(0, session.expiresAt - Date.now()),
    );
    return () => window.clearTimeout(timeout);
  }, [session]);

  async function login(userType, credentials) {
    storeSession(await loginAccount(userType, credentials));
  }

  async function signup(userType, details) {
    storeSession(await signupAccount(userType, details));
  }

  async function logout() {
    loggingOut.current = true;
    try {
      const pending = renewing.current?.promise;
      await pending;
      const refreshToken = sessionStorage.getItem("refresh_token");
      if (!refreshToken) {
        if (pending) return;
        throw new Error("Unable to log out because the session token is missing.");
      }

      await logoutAccount(refreshToken);

      if (sessionStorage.getItem("refresh_token") === refreshToken) {
        sessionStorage.removeItem("access_token");
        sessionStorage.removeItem("refresh_token");
        setSession(null);
      }
    } finally {
      loggingOut.current = false;
    }
  }

  const status = session === undefined
    ? "initializing"
    : session
      ? "authenticated"
      : "unauthenticated";

  const account = status === "authenticated" ? session.account : null;

  return (
    <AuthContext value={{ status, account, accessToken: session?.accessToken, expiresAt: session?.expiresAt,
      renewAccessSession, login, signup, logout }}>
      {children}
    </AuthContext>
  );
}
