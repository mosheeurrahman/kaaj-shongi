const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:5000").replace(/\/$/, "");

async function getJson(path, signal) {
  const response = await fetch(`${API_URL}${path}`, { cache: "no-store", signal });
  if (!response.ok) {
    throw new Error(`Backend endpoint ${path} returned HTTP ${response.status}`);
  }
  return response.json();
}

export async function getAppInfo(signal) {
  const data = await getJson("/", signal);
  const fields = ["message", "name", "version", "description"];
  if (!fields.every((field) => typeof data?.[field] === "string")) {
    throw new Error("Invalid backend metadata response");
  }
  return data;
}

export async function getHealth(signal) {
  const data = await getJson("/api/health", signal);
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
