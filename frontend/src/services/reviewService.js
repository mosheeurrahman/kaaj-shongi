import { deleteJson, getJson, patchJson, postJson } from "./api.js";

// -- review: Fetches reviews dashboard (summary, pending bookings, submitted reviews)
export function fetchReviewsDashboard(signal) {
  return getJson("/api/reviews/dashboard", { authenticated: true, signal });
}

// -- review: Sends POST /api/reviews to create a review
export function submitBookingReview(bookingId, rating, comment) {
  return postJson(
    "/api/reviews",
    { booking_id: bookingId, rating, comment },
    { authenticated: true }
  );
}

// -- review: Sends PATCH /api/reviews/{id} to update a review
export function updateCustomerReview(reviewId, rating, comment) {
  return patchJson(
    `/api/reviews/${encodeURIComponent(reviewId)}`,
    { rating, comment },
    { authenticated: true }
  );
}

export function deleteCustomerReview(reviewId) {
  return deleteJson(`/api/reviews/${encodeURIComponent(reviewId)}`, {
    authenticated: true,
  });
}

export function submitReviewReply(reviewId, body) {
  return postJson(
    `/api/reviews/${encodeURIComponent(reviewId)}/reply`,
    { body },
    { authenticated: true }
  );
}

export function updateReviewReply(reviewId, body) {
  return patchJson(
    `/api/reviews/${encodeURIComponent(reviewId)}/reply`,
    { body },
    { authenticated: true }
  );
}

export function deleteReviewReply(reviewId) {
  return deleteJson(`/api/reviews/${encodeURIComponent(reviewId)}/reply`, {
    authenticated: true,
  });
}
