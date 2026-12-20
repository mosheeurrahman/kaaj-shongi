import { getBlob, getJson, patchJson, postJson } from "./api.js";

const sessionKey = "kaajshongi_admin_session";
const prefix = "/api/admin";
const signOutListeners = new Set();
let currentSession;

function acceptTokens(tokens) {
  if (
    typeof tokens?.access_token !== "string" || !tokens.access_token ||
    typeof tokens.refresh_token !== "string" || !tokens.refresh_token
  ) {
    throw new Error("The admin session response was invalid. Please sign in again.");
  }
  return { access_token: tokens.access_token, refresh_token: tokens.refresh_token };
}

function readSession() {
  if (currentSession !== undefined) return currentSession;
  try {
    currentSession = { tokens: acceptTokens(JSON.parse(sessionStorage.getItem(sessionKey))) };
  } catch {
    currentSession = null;
  }
  return currentSession;
}

export function hasAdminSession() {
  return Boolean(readSession());
}

function persistSession(session) {
  try {
    sessionStorage.setItem(sessionKey, JSON.stringify(session.tokens));
  } catch {
    // The session remains available in this page when storage is disabled.
  }
}

function sessionError() {
  return Object.assign(new Error("Sign in to the admin portal to continue."), { status: 401 });
}

function signOut(session) {
  if (currentSession !== session) return;
  currentSession = null;
  try {
    sessionStorage.removeItem(sessionKey);
  } catch {
    // Browser storage may be unavailable.
  }
  for (const listener of signOutListeners) listener();
}

export function subscribeToAdminSignOut(listener) {
  signOutListeners.add(listener);
  return () => signOutListeners.delete(listener);
}

function bearer(tokens) {
  return { Authorization: `Bearer ${tokens.access_token}` };
}

async function readIdentity(headers) {
  const account = await getJson(`${prefix}/auth/me`, { headers });
  if (account?.role !== "admin") throw sessionError();
  return account;
}

function renew(session) {
  if (session.renewing) return session.renewing;

  session.renewing = postJson(`${prefix}/auth/refresh`, {
    refresh_token: session.tokens.refresh_token,
  }).then((tokens) => {
    if (currentSession !== session) throw sessionError();
    session.tokens = acceptTokens(tokens);
    persistSession(session);
  }).catch((error) => {
    if (error.status === 401 || error.status === 403) signOut(session);
    throw error;
  }).finally(() => {
    session.renewing = null;
  });
  return session.renewing;
}

async function adminRequest(send, signal) {
  const session = readSession();
  if (!session || session.loggingOut) throw sessionError();
  const tokens = session.tokens;
  async function sendForSession(accessTokens) {
    const data = await send(bearer(accessTokens));
    if (currentSession !== session || session.loggingOut) throw sessionError();
    return data;
  }
  try {
    return await sendForSession(tokens);
  } catch (error) {
    if (error.status !== 401 || signal?.aborted) throw error;
    if (currentSession !== session || session.loggingOut) throw sessionError();
    if (session.tokens === tokens) await renew(session);
    signal?.throwIfAborted();
    if (currentSession !== session || session.loggingOut) throw sessionError();
    try {
      return await sendForSession(session.tokens);
    } catch (retryError) {
      if (retryError.status === 401) signOut(session);
      throw retryError;
    }
  }
}

export async function loginAdmin(credentials) {
  const tokens = acceptTokens(await postJson(`${prefix}/auth/login`, credentials));
  const account = await readIdentity(bearer(tokens));
  currentSession = { tokens };
  persistSession(currentSession);
  return account;
}

export function restoreAdmin({ reload = false } = {}) {
  if (reload) currentSession = undefined;
  const session = readSession();
  if (!session) return Promise.resolve(null);
  session.restoring ??= adminRequest(readIdentity).finally(() => {
    session.restoring = null;
  });
  return session.restoring;
}

export async function logoutAdmin() {
  const session = readSession();
  if (!session || session.loggingOut) return;
  session.loggingOut = true;
  try {
    await session.renewing?.catch(() => {});
    if (currentSession !== session) return;
    await postJson(`${prefix}/auth/logout`, { refresh_token: session.tokens.refresh_token });
    signOut(session);
  } catch (error) {
    if (error.status !== 401) throw error;
    signOut(session);
  } finally {
    session.loggingOut = false;
  }
}

export function getAdminDisputes({ page = 1, limit = 10, status } = {}, signal) {
  const query = new URLSearchParams({ page, limit });
  if (status) query.set("status", status);
  return adminRequest((headers) => getJson(`${prefix}/disputes?${query}`, { headers, signal }), signal);
}

export function getAdminDispute(disputeId, signal) {
  return adminRequest((headers) => getJson(`${prefix}/disputes/${encodeURIComponent(disputeId)}`, {
    headers, signal,
  }), signal);
}

export function startAdminDisputeReview(disputeId) {
  return adminRequest((headers) => patchJson(`${prefix}/disputes/${encodeURIComponent(disputeId)}/review`, undefined, {
    headers,
  }));
}

export function resolveAdminDispute(disputeId, decision) {
  return adminRequest((headers) => patchJson(`${prefix}/disputes/${encodeURIComponent(disputeId)}/resolve`, decision, {
    headers,
  }));
}

export function getAdminRefundRequests({ page, limit, status }, signal) {
  const query = new URLSearchParams({ page, limit });
  if (status) query.set("status", status);
  return adminRequest((headers) => getJson(`${prefix}/refund-requests?${query}`, { headers, signal }), signal);
}

export function reviewAdminRefundRequest(requestId, decision, note) {
  const path = `${prefix}/refund-requests/${encodeURIComponent(requestId)}/review`;
  return adminRequest((headers) => patchJson(path, { decision, review_note: note }, { headers }));
}

export function processAdminRefundRequest(requestId) {
  const path = `${prefix}/refund-requests/${encodeURIComponent(requestId)}/process`;
  return adminRequest((headers) => postJson(path, undefined, { headers }));
}

export function getAdminVerifications({ page, status }, signal) {
  const query = new URLSearchParams({ page, limit: 10 });
  if (status) query.set("status", status);
  return adminRequest((headers) => getJson(`${prefix}/verifications?${query}`, { headers, signal }), signal);
}

export function getAdminVerification(id, signal) {
  const path = `${prefix}/verifications/${encodeURIComponent(id)}`;
  return adminRequest((headers) => getJson(path, { headers, signal }), signal);
}

export function getAdminVerificationDocument(id, kind, signal) {
  const path = `${prefix}/verifications/${encodeURIComponent(id)}/documents/${encodeURIComponent(kind)}`;
  return adminRequest((headers) => getBlob(path, { headers, signal }), signal);
}

export function reviewVerification(id, decision, reason) {
  const path = `${prefix}/verifications/${encodeURIComponent(id)}`;
  return adminRequest((headers) => patchJson(path, { decision, reason: reason || undefined }, { headers }));
}
