const API_URL = (import.meta.env?.VITE_API_URL?.trim() || "http://localhost:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message, status, detail = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export async function apiRequest(
  path,
  { method = "GET", body, accessToken, headers, signal, cache } = {},
) {
  const requestHeaders = new Headers(headers);
  requestHeaders.set("Accept", "application/json");

  if (accessToken) {
    requestHeaders.set("Authorization", `Bearer ${accessToken}`);
  }

  let requestBody = body;
  if (body instanceof FormData) {
    // Let the browser add the multipart boundary.
    requestHeaders.delete("Content-Type");
  } else if (body !== undefined) {
    requestHeaders.set("Content-Type", "application/json");
    requestBody = JSON.stringify(body);
  }

  const response = await fetch(`${API_URL}${path}`, {
    method,
    headers: requestHeaders,
    body: requestBody,
    signal,
    cache,
  });

  const responseBody = await response.text();
  let data = null;
  if (responseBody && response.headers.get("Content-Type")?.includes("json")) {
    try {
      data = JSON.parse(responseBody);
    } catch {
      if (response.ok) {
        throw new ApiError("The API returned invalid JSON.", response.status);
      }
    }
  } else if (responseBody && response.ok) {
    throw new ApiError("Expected a JSON response from the API.", response.status);
  }

  if (!response.ok) {
    const detail = data?.detail ?? null;
    let message = `Request failed (HTTP ${response.status}).`;
    if (typeof detail === "string" && detail) {
      message = detail;
    } else if (Array.isArray(detail)) {
      message = "Some request fields are invalid.";
    }
    throw new ApiError(message, response.status, detail);
  }

  return data;
}

export async function getAppInfo(signal) {
  const data = await apiRequest("/", { signal, cache: "no-store" });
  const fields = ["message", "name", "version", "description"];
  if (!fields.every((field) => typeof data?.[field] === "string")) {
    throw new Error("Invalid backend metadata response");
  }
  return data;
}

export async function getHealth(signal) {
  const data = await apiRequest("/api/health", { signal, cache: "no-store" });
  if (
    data?.status !== "ok" ||
    !Number.isInteger(data.uptimeSeconds) ||
    typeof data.timestamp !== "string" ||
    !Number.isFinite(Date.parse(data.timestamp))
  ) {
    throw new Error("Invalid backend health response");
  }
  return data;
}
