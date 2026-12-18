import { useEffect, useState } from "react";
import { loginAdmin, logoutAdmin, restoreAdmin, subscribeToAdminSignOut } from "../services/adminService.js";
import { AdminAuthContext } from "./AdminAuthContext.js";

const signedOut = { status: "unauthenticated" };

export default function AdminAuthProvider({ children }) {
  const [auth, setAuth] = useState({ status: "initializing" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    const unsubscribe = subscribeToAdminSignOut(() => setAuth(signedOut));

    function checkSession(reload = false) {
      restoreAdmin({ reload }).then((account) => {
        if (active) setAuth(account ? { status: "authenticated", account } : signedOut);
      }).catch((error) => {
        if (!active) return;
        setAuth(error.status === 401 ? signedOut : { status: "unavailable" });
      });
    }

    function handlePageShow(event) {
      if (event.persisted) {
        setAuth({ status: "initializing" });
        checkSession(true);
      }
    }

    checkSession();
    window.addEventListener("pageshow", handlePageShow);
    return () => {
      active = false;
      unsubscribe();
      window.removeEventListener("pageshow", handlePageShow);
    };
  }, [attempt]);

  async function login(credentials) {
    const account = await loginAdmin(credentials);
    setAuth({ status: "authenticated", account });
  }

  function retry() {
    setAuth({ status: "initializing" });
    setAttempt((previous) => previous + 1);
  }

  return (
    <AdminAuthContext value={{ ...auth, login, logout: logoutAdmin, retry }}>
      {children}
    </AdminAuthContext>
  );
}
