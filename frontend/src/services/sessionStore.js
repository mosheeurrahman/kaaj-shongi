const key = "kaajshongi.session";
const change = "kaajshongi:session";
const legacyKeys = ["access_token", "refresh_token", "kaajshongi_admin_session"];

// All roles share one atomic record. JWT claims guide navigation only.
export function parseSession(tokens) {
  try {
    const { access_token: accessToken, refresh_token: refreshToken } = tokens;
    const parts = accessToken.split(".");
    if (parts.length !== 3 || parts.some((part) => !part) || typeof refreshToken !== "string" || !refreshToken) return null;
    const claims = JSON.parse(atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")));
    if (claims.type !== "access" || !["admin", "customer", "provider"].includes(claims.role) ||
        typeof claims.sub !== "string" || !claims.sub || typeof claims.sid !== "string" || !claims.sid ||
        !Number.isFinite(claims.exp)) return null;
    const name = typeof claims.name === "string" ? claims.name : undefined;
    return {
      id: claims.sid, account: { id: claims.sub, role: claims.role, name },
      expiresAt: claims.exp * 1000, accessToken, refreshToken,
    };
  } catch {
    return null;
  }
}

export function readSession() {
  const value = localStorage.getItem(key);
  if (!value) return null;
  try {
    return parseSession(JSON.parse(value));
  } catch {
    return null;
  }
}

// A suspended tab may still show the last account when another tab signs in.
let verifiedId = null;

export function setVerifiedSession(id) {
  verifiedId = id;
}

export function currentSession() {
  const session = readSession();
  return session?.id === verifiedId ? session : null;
}

export function withSessionLock(task) {
  if (!navigator.locks) throw new Error("Secure sign-in requires HTTPS or localhost and a browser with Web Locks.");
  return navigator.locks.request(key, task);
}

function clearAccountData() {
  for (const name of Object.keys(sessionStorage)) {
    if (name.startsWith("kaajshongi:discovery-")) sessionStorage.removeItem(name);
  }
}

export function saveSession(session) {
  const previous = readSession();
  if (!session || previous?.id !== session.id) {
    clearAccountData();
    localStorage.removeItem("kaajshongi_dismissed_notifications");
    localStorage.removeItem("kaajshongi_read_notifications");
  }
  if (session) {
    localStorage.setItem(key, JSON.stringify({
      access_token: session.accessToken, refresh_token: session.refreshToken,
    }));
  } else {
    localStorage.removeItem(key);
  }
  window.dispatchEvent(new Event(change));
}

export function discardSession(accessToken) {
  return withSessionLock(() => {
    if (readSession()?.accessToken === accessToken) saveSession(null);
  });
}

export function initializeStorage() {
  // Old per-tab sessions cannot be reconciled safely. Require a new sign-in.
  return withSessionLock(() => {
    let legacy = false;
    for (const storage of [localStorage, sessionStorage]) {
      for (const name of legacyKeys) {
        if (storage.getItem(name) !== null) legacy = true;
        storage.removeItem(name);
      }
    }
    if (legacy || (localStorage.getItem(key) && !readSession())) saveSession(null);
  });
}

export function watchSession(sync, profileChanged) {
  function onStorage(event) {
    if (event.key === "kaajshongi.profile-change") return profileChanged();
    if (event.key !== key && event.key !== null) return;
    if (!event.newValue || !event.oldValue) clearAccountData();
    sync();
  }
  function onShow(event) {
    if (event.persisted) sync();
  }
  window.addEventListener(change, sync);
  window.addEventListener("storage", onStorage);
  window.addEventListener("pageshow", onShow);
  return () => {
    window.removeEventListener(change, sync);
    window.removeEventListener("storage", onStorage);
    window.removeEventListener("pageshow", onShow);
  };
}

// Refresh verified identity without replacing or rotating the token pair.
export function notifyProfileChange() {
  localStorage.setItem("kaajshongi.profile-change", crypto.randomUUID());
  window.dispatchEvent(new Event(change));
}
