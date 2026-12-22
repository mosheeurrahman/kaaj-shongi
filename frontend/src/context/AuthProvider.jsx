import { useCallback, useEffect, useState } from "react";
import { loginAccount, logoutAccount, refreshAccount, signupAccount, verifyIdentity } from "../services/authService.js";
import { discardSession, initializeStorage, readSession, setVerifiedSession, watchSession } from "../services/sessionStore.js";
import { AuthContext } from "./AuthContext.js";

export default function AuthProvider({ children }) {
  const [session, setSession] = useState(undefined);
  const [failure, setFailure] = useState("");
  const [profileRevision, setProfileRevision] = useState(0);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    let generation = 0;

    async function sync() {
      const version = ++generation;
      const next = readSession();
      setFailure("");
      if (!next) {
        setVerifiedSession(null);
        setSession(null);
        return;
      }
      if (next.expiresAt <= Date.now()) {
        await discardSession(next.accessToken);
        return;
      }
      setSession((previous) => previous?.id === next.id ? previous : undefined);
      try {
        const account = await verifyIdentity(next);
        if (active && generation === version && readSession()?.accessToken === next.accessToken) {
          setVerifiedSession(next.id);
          setSession({ ...next, account });
        }
      } catch (error) {
        if (!active || generation !== version) return;
        if (error.status === 401 || error.status === 403) await discardSession(next.accessToken);
        else setFailure("Could not verify your session. Check your connection and try again.");
      }
    }

    let unsubscribe;
    async function start() {
      try {
        await initializeStorage();
        if (!active) return;
        unsubscribe = watchSession(sync, () => {
          setProfileRevision((value) => value + 1);
          void sync();
        });
        await sync();
      } catch {
        if (active) setFailure("Sign-in requires browser storage and Web Locks on HTTPS or localhost.");
      }
    }
    start();
    return () => {
      active = false;
      setVerifiedSession(null);
      unsubscribe?.();
    };
  }, [attempt]);

  useEffect(() => {
    if (!session) return;
    const expire = () => {
      if (session.expiresAt <= Date.now()) void discardSession(session.accessToken);
    };
    const timer = window.setTimeout(expire, Math.max(0, session.expiresAt - Date.now()));
    document.addEventListener("visibilitychange", expire);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", expire);
    };
  }, [session]);

  const renewAccessSession = useCallback(() => {
    if (session) return refreshAccount(session).catch(() => {});
  }, [session]);

  if (failure) {
    return <main className="admin-session-status">
      <p role="alert">{failure}</p>
      <button type="button" onClick={() => setAttempt((value) => value + 1)}>Try again</button>
    </main>;
  }
  if (session === undefined) return null;

  return (
    <AuthContext key={session?.id ?? "guest"} value={{
      profileRevision,
      status: session ? "authenticated" : "unauthenticated",
      account: session?.account ?? null, accessToken: session?.accessToken, expiresAt: session?.expiresAt,
      renewAccessSession, login: loginAccount, signup: signupAccount, logout: () => logoutAccount(session?.id),
    }}>
      {children}
    </AuthContext>
  );
}
