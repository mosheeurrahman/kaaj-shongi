import { deleteJson, getJson, patchJson, postForm, postJson, putJson } from "./api.js";

const authenticated = { authenticated: true };

export function updateProviderProfile(profile) {
  return putJson("/api/provider/profile/me", profile, authenticated);
}

export function uploadProfilePicture(formData) {
  return postForm("/api/provider/profile/me/picture", formData, authenticated);
}

export function getProviderDashboard(signal) {
  return getJson("/api/provider/services/dashboard", { ...authenticated, signal });
}

export function getProviderService(serviceId, signal) {
  return getJson(`/api/provider/services/${serviceId}`, { ...authenticated, signal });
}

function servicePayload(form) {
  return {
    category_id: form.category_id,
    service_name: form.service_name.trim(),
    description: form.description.trim() || null,
    price: Number(form.price),
    included_details: form.included_details.trim() || null,
    excluded_details: form.excluded_details.trim() || null,
  };
}

export function createService(form) {
  return postJson("/api/services", servicePayload(form), authenticated);
}

export function updateService(serviceId, form) {
  return putJson(`/api/services/${serviceId}`, servicePayload(form), authenticated);
}

export function deactivateService(serviceId) {
  return deleteJson(`/api/services/${serviceId}`, authenticated);
}

export function reactivateService(serviceId) {
  return patchJson(`/api/provider/services/${serviceId}/reactivate`, {}, authenticated);
}

export function uploadPortfolio(serviceId, selectedFiles) {
  const body = new FormData();
  for (const { file } of selectedFiles) body.append("files", file);
  return postForm(`/api/services/${serviceId}/portfolio`, body, authenticated);
}

export function deletePortfolioImage(serviceId, imageId) {
  return deleteJson(`/api/services/${serviceId}/portfolio/${imageId}`, authenticated);
}
