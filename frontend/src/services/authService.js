import { getJson, postJson } from "./api.js";
import { parseSession, readSession, saveSession, withSessionLock } from "./sessionStore.js";

function prefix(role) {
  return role === "admin" ? "/api/admin/auth" : "/api/auth";
}

export function sessionError() {
  return Object.assign(new Error("Please sign in again."), { status: 401 });
}

export async function verifyIdentity(session) {
  const { role, id } = session.account;
  const identity = await getJson(`${prefix(role)}/me`, {
    headers: { Authorization: `Bearer ${session.accessToken}` },
  });
  if (identity?.role !== role || identity.user_id !== id || identity.session_id !== session.id) throw sessionError();
  return { ...session.account, name: identity.name ?? session.account.name };
}

function authenticate(role, action, data) {
  return withSessionLock(async () => {
    if (readSession()) throw new Error("Log out of your current account before signing in.");
    const path = role === "admin" ? "/api/admin/auth/login" : `/api/auth/${role}/${action}`;
    const session = parseSession(await postJson(path, data));
    if (!session || session.account.role !== role || session.expiresAt <= Date.now()) throw sessionError();
    saveSession(session);
  });
}

export function loginAccount(role, credentials) {
  if (!["customer", "provider", "admin"].includes(role)) throw sessionError();
  return authenticate(role, "login", credentials);
}

export function signupAccount(role, details) {
  if (!["customer", "provider"].includes(role)) throw sessionError();
  return authenticate(role, "signup", details);
}

export function refreshAccount(expected) {
  return withSessionLock(async () => {
    const current = readSession();
    if (!current || current.id !== expected.id) throw sessionError();
    if (current.refreshToken !== expected.refreshToken) return current;
    try {
      const tokens = await postJson(`${prefix(current.account.role)}/refresh`, { refresh_token: current.refreshToken });
      const next = parseSession(tokens);
      if (!next || next.id !== current.id || next.account.role !== current.account.role ||
          next.account.id !== current.account.id || next.expiresAt <= Date.now()) throw sessionError();
      if (readSession()?.refreshToken !== current.refreshToken) throw sessionError();
      saveSession(next);
      return next;
    } catch (error) {
      if ([401, 403].includes(error.status) && readSession()?.refreshToken === current.refreshToken) saveSession(null);
      throw error;
    }
  });
}

export function logoutAccount(sessionId) {
  return withSessionLock(async () => {
    const current = readSession();
    if (!current || current.id !== sessionId) return;
    try {
      await postJson(`${prefix(current.account.role)}/logout`, { refresh_token: current.refreshToken });
    } catch (error) {
      if (error.status !== 401) throw error;
    }
    if (readSession()?.id === sessionId) saveSession(null);
  });
}
