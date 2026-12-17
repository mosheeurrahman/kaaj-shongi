// Feature 3.3: Real-Time Customer-Provider Communication — Member 4 (Fuad)

import { getJson, postForm, postJson } from "./api.js";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:5000").replace(/\/$/, "");

export function fetchConversations(signal) {
  return getJson("/api/chat/conversations", { authenticated: true, signal });
}

export function openBookingConversation(bookingId) {
  return postJson(`/api/chat/bookings/${encodeURIComponent(bookingId)}/conversation`, {}, {
    authenticated: true,
  });
}

export function fetchConversationMessages(conversationId, signal) {
  return getJson(`/api/chat/conversations/${encodeURIComponent(conversationId)}/messages`, {
    authenticated: true,
    signal,
  });
}

export function sendTextMessageRest(conversationId, body) {
  return postJson(
    `/api/chat/conversations/${encodeURIComponent(conversationId)}/messages`,
    { body },
    { authenticated: true }
  );
}

export function sendAttachmentMessage(conversationId, body, files) {
  const formData = new FormData();
  formData.append("body", body || "");
  for (const file of files) {
    formData.append("files", file);
  }
  return postForm(
    `/api/chat/conversations/${encodeURIComponent(conversationId)}/attachments`,
    formData,
    { authenticated: true }
  );
}

export function buildChatWebSocketUrl(conversationId) {
  const wsBase = API_URL.replace(/^http/i, "ws");
  return `${wsBase}/api/chat/ws/${encodeURIComponent(conversationId)}`;
}
