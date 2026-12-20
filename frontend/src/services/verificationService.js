import { getBlob, getJson, postForm, postJson } from "./api.js";

const base = "/api/provider/verification";

export const documents = {
  identity: "Identity document",
  certificate: "Professional or training certificate",
  trade_license: "Trade license",
};

export function getVerification(signal) {
  return getJson(base, { authenticated: true, signal });
}

export function applyForVerification(form) {
  return postForm(`${base}/applications`, form, { authenticated: true });
}

export function getVerificationDocument(id, kind, signal) {
  return getBlob(`${base}/applications/${encodeURIComponent(id)}/documents/${encodeURIComponent(kind)}`, {
    authenticated: true, signal,
  });
}

export function startSubscriptionCheckout() {
  return postJson(`${base}/subscriptions/checkout`, undefined, { authenticated: true });
}

export function checkSubscription(id) {
  return postJson(`${base}/subscriptions/${encodeURIComponent(id)}/check`, undefined, { authenticated: true });
}

export function cancelSubscription(id) {
  return postJson(`${base}/subscriptions/${encodeURIComponent(id)}/cancel`, undefined, { authenticated: true });
}
