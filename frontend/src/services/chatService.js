// Feature 3.3: Real-Time Customer-Provider Communication — Member 4 (Fuad)

import { apiWebSocketUrl, getJson, postForm, postJson } from "./api.js";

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
  return apiWebSocketUrl(`/api/chat/ws/${encodeURIComponent(conversationId)}`);
}
