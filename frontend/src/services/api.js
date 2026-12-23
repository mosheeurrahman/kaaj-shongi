import { discardSession, currentSession } from "./sessionStore.js";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:5000").replace(/\/$/, "");

export function apiWebSocketUrl(path) {
  const url = new URL(`${API_URL}${path}`, window.location.origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.href;
}

async function request(path, {
  method = "GET",
  body,
  authenticated = false,
  headers: additionalHeaders = {},
  signal,
  responseType = "json",
} = {}) {
  const headers = { ...additionalHeaders };

  const session = authenticated ? currentSession() : null;
  if (authenticated) {
    const accessToken = session?.accessToken;

    if (!accessToken || session.account.role === "admin" || session.expiresAt <= Date.now()) {
      throw Object.assign(new Error("Please log in to continue."), { status: 401 });
    }

    headers.Authorization = `Bearer ${accessToken}`;
  }

  let requestBody;

  if (body instanceof FormData) {
    requestBody = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    requestBody = JSON.stringify(body);
  }

  const isAuth = path.startsWith("/api/auth/") || path.startsWith("/api/admin/auth/");
  const deadline = isAuth ? AbortSignal.timeout(25_000) : null;
  let response;
  let data;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: requestBody,
      signal: deadline && signal ? AbortSignal.any([signal, deadline]) : deadline ?? signal,
    });

    data = response.ok && responseType === "blob"
      ? await response.blob()
      : await response.json().catch(() => null);
    deadline?.throwIfAborted();
  } catch (error) {
    if (!isAuth || signal?.aborted) throw error;
    throw new Error(deadline.aborted
      ? "Authentication timed out. Please try again."
      : "Could not reach the authentication service. Check your connection and try again.");
  }

  if (session && currentSession()?.id !== session.id) {
    throw Object.assign(new Error("Your session changed."), { status: 401 });
  }
  if (session && response.status === 401) await discardSession(session.accessToken);

  if (!response.ok) {
    const detail = data?.detail;
    const errorMessage = typeof detail === "string" ? detail
      : Array.isArray(detail) ? detail.map((error) => error?.msg || "Invalid input").join(", ")
      : typeof detail?.message === "string" ? detail.message
      : "Something went wrong. Please try again.";

    throw Object.assign(new Error(errorMessage), {
      status: response.status, detail, retryAfter: response.headers.get("Retry-After"),
    });
  }

  return data;
}

export function getJson(path, options = {}) {
  return request(path, { ...options, method: "GET" });
}

export function getBlob(path, options = {}) {
  return request(path, { ...options, method: "GET", responseType: "blob" });
}

export function postJson(path, body, options = {}) {
  return request(path, { ...options, method: "POST", body });
}

export function patchJson(path, body, options = {}) {
  return request(path, { ...options, method: "PATCH", body });
}

export function putJson(path, body, options = {}) {
  return request(path, { ...options, method: "PUT", body });

}

export function deleteJson(path, options = {}) {
  return request(path, { ...options, method: "DELETE" });
}

export function postForm(path, formData, options = {}) {
  return request(path, { ...options, method: "POST", body: formData });
}
