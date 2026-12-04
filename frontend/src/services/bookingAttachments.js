export const PROBLEM_IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"];
const MAX_IMAGE_SIZE = 5 * 1024 * 1024;

export function validateProblemImages(files) {
  if (files.length < 1 || files.length > 5) return "Choose 1 to 5 images for this upload.";
  if (files.some((file) => !PROBLEM_IMAGE_TYPES.includes(file.type))) {
    return "Choose JPEG, PNG, or WebP images.";
  }
  if (files.some((file) => file.size === 0 || file.size > MAX_IMAGE_SIZE)) {
    return "Each image must be nonempty and no larger than 5 MiB.";
  }
  return "";
}

function attachmentPath(bookingId) {
  return `/api/bookings/${encodeURIComponent(bookingId)}/attachments`;
}

export async function uploadProblemImages(request, bookingId, serviceId, files, signal) {
  const body = new FormData();
  body.append("service_id", serviceId);
  for (const file of files) body.append("files", file);

  const data = await request(attachmentPath(bookingId), { method: "POST", body, signal });
  if (data?.booking_id !== bookingId || data.service_id !== serviceId ||
      !Array.isArray(data.attachment_paths) || data.attachment_paths.length !== files.length ||
      typeof data.message !== "string") {
    throw new Error("The upload response could not be verified.");
  }
  return data.message;
}

function isSignedImageUrl(value) {
  if (typeof value !== "string") return false;
  try {
    return ["https:", "http:"].includes(new URL(value).protocol);
  } catch {
    return false;
  }
}

export async function getProblemImages(request, bookingId, serviceId, signal, now = Date.now) {
  const requestedAt = now();
  const query = new URLSearchParams({ service_id: serviceId });
  const data = await request(`${attachmentPath(bookingId)}?${query}`, { signal, cache: "no-store" });
  if (data?.booking_id !== bookingId || data.service_id !== serviceId ||
      !Array.isArray(data.attachments) || !data.attachments.every((item) => isSignedImageUrl(item?.signed_url)) ||
      !Number.isInteger(data.expires_in) || data.expires_in <= 0) {
    throw new Error("The booking image response could not be read.");
  }
  return {
    urls: data.attachments.map(({ signed_url }) => signed_url),
    expiresAt: requestedAt + data.expires_in * 1000,
  };
}
