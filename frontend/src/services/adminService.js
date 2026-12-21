import { getBlob, getJson, patchJson, postJson } from "./api.js";
import { refreshAccount, sessionError } from "./authService.js";
import { discardSession, currentSession } from "./sessionStore.js";

const prefix = "/api/admin";

async function adminRequest(send, signal) {
  const session = currentSession();
  if (session?.account.role !== "admin") throw sessionError();

  async function sendForSession(current) {
    const data = await send({ Authorization: `Bearer ${current.accessToken}` });
    if (currentSession()?.id !== current.id) throw sessionError();
    return data;
  }

  try {
    return await sendForSession(session);
  } catch (error) {
    if (error.status !== 401 || signal?.aborted) throw error;
    const updated = await refreshAccount(session);
    signal?.throwIfAborted();
    try {
      return await sendForSession(updated);
    } catch (retryError) {
      if (retryError.status === 401) await discardSession(updated.accessToken);
      throw retryError;
    }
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
