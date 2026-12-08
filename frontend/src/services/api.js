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



async function postJson(path, body) {
  const response = await fetch(`${API_URL}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });

  const data = await response.json().catch(() => null);

  if (!response.ok) {
    const errorMessage =
      typeof data?.detail === "string"
        ? data.detail
        : Array.isArray(data?.detail)
          ? data.detail.map((error) => error.msg).join(", ")
          : "Something went wrong. Please try again.";

    throw new Error(errorMessage);
  }

  return data;
}

export async function signupAccount(userType, formData) {
  let endpoint;

  if (userType === "customer") {
    endpoint = "/api/auth/customer/signup";
  } else if (userType === "provider") {
    endpoint = "/api/auth/provider/signup";
  } else {
    throw new Error("Invalid account type");
  }

  return postJson(endpoint, formData);
}



export async function loginAccount(userType, formData) {
  let endpoint;

  if (userType === "customer") {
    endpoint = "/api/auth/customer/login";
  } else if (userType === "provider") {
    endpoint = "/api/auth/provider/login";
  } else {
    throw new Error("Invalid account type");
  }

  return postJson(endpoint, formData);
}
