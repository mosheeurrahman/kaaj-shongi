import { getJson, postJson, putJson } from "./api.js";

export function searchAddresses(query, signal) {
  return postJson("/api/location/search", { query }, { signal });
}

export function reverseAddress(point, signal) {
  return postJson("/api/location/reverse", point, { signal });
}

export function getCustomerProfile(signal) {
  return getJson("/api/customers/me/profile", { authenticated: true, signal });
}

export function updateCustomerProfile(profile) {
  return putJson("/api/customers/me/profile", profile, { authenticated: true });
}
