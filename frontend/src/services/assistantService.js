import { deleteJson, getJson, postJson } from "./api.js";

const sessionsPath = "/api/assistant/sessions";

export function listAssistantSessions(limit, offset, signal) {
  const query = new URLSearchParams({ limit, offset });
  return getJson(`${sessionsPath}?${query}`, { authenticated: true, signal });
}

export function createAssistantSession() {
  return postJson(sessionsPath, undefined, { authenticated: true });
}

export function getAssistantSession(sessionId, signal) {
  return getJson(`${sessionsPath}/${encodeURIComponent(sessionId)}`, { authenticated: true, signal });
}

export function sendAssistantMessage(sessionId, message) {
  const path = `${sessionsPath}/${encodeURIComponent(sessionId)}/messages`;
  return postJson(path, message, { authenticated: true });
}

export function deleteAssistantSession(sessionId) {
  return deleteJson(`${sessionsPath}/${encodeURIComponent(sessionId)}`, { authenticated: true });
}
