import { postJson } from "./api.js";

function authEndpoint(userType, action) {
  if (userType !== "customer" && userType !== "provider") {
    throw new Error("Invalid account type");
  }

  return "/api/auth/" + userType + "/" + action;
}

export async function loginAccount(userType, credentials) {
  return postJson(authEndpoint(userType, "login"), credentials);
}

export async function signupAccount(userType, details) {
  return postJson(authEndpoint(userType, "signup"), details);
}

export async function logoutAccount(refreshToken) {
  return postJson("/api/auth/logout", { refresh_token: refreshToken });
}

export function refreshAccount(refreshToken) {
  return postJson("/api/auth/refresh", { refresh_token: refreshToken });
}
