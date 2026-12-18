/* Feature 4.4: Rating and Review System — Member 4 (Fuad) */

import { useCallback, useEffect, useState } from "react";
import { useAuth } from "../../hooks/useAuth.js";
import {
  deleteCustomerReview,
  deleteReviewReply,
  fetchReviewsDashboard,
  submitBookingReview,
  submitReviewReply,
  updateCustomerReview,
  updateReviewReply,
} from "../../services/reviewService.js";
import "./ReviewsPage.css";

function formatDateLabel(isoValue) {
  if (!isoValue) return "";
  const d = new Date(isoValue);
  if (Number.isNaN(d.getTime())) return isoValue;
  return d.toLocaleDateString("en-BD", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function StarRatingDisplay({ value }) {
  const rounded = Math.max(0, Math.min(5, Number(value) || 0));
  return (
    <span className="rev-stars" aria-label={`${rounded} out of 5 stars`}>
      {[1, 2, 3, 4, 5].map((star) => (
        <span
          key={star}
          className={`rev-star ${star <= Math.round(rounded) ? "is-filled" : ""}`}
          aria-hidden="true"
        >
          {star <= Math.round(rounded) ? "★" : "☆"}
        </span>
      ))}
    </span>
  );
}

function StarRatingInput({ value, onChange, labelPrefix }) {
  return (
    <div className="rev-star-picker" role="group" aria-label={`${labelPrefix} star rating`}>
      {[1, 2, 3, 4, 5].map((star) => {
        const selected = star <= value;
        return (
          <button
            key={star}
            type="button"
            className={`rev-star-btn ${selected ? "is-selected" : ""}`}
            onClick={() => onChange(star)}
            aria-label={`${star} ${star === 1 ? "star" : "stars"}`}
            aria-pressed={value === star}
          >
            ★
          </button>
        );
      })}
      <span className="rev-star-caption">{value} / 5</span>
    </div>
  );
}

export default function ReviewsPage() {
  const { account } = useAuth();
  const isProvider = account?.role === "provider";

  const [dashboard, setDashboard] = useState({
    role: account?.role || "customer",
    summary: { average_rating: 0, total_reviews: 0 },
    pending_bookings: [],
    reviews: [],
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busyKey, setBusyKey] = useState("");

  // Per-pending-booking draft state: { [bookingId]: { rating, comment } }
  const [drafts, setDrafts] = useState({});

  // Customer edit review state
  const [editingReviewId, setEditingReviewId] = useState("");
  const [editRating, setEditRating] = useState(5);
  const [editComment, setEditComment] = useState("");

  // Provider reply draft/edit state
  const [activeReplyReviewId, setActiveReplyReviewId] = useState("");
  const [replyText, setReplyText] = useState("");
  const [replyMode, setReplyMode] = useState("create"); // "create" | "edit"

  const refreshDashboard = useCallback(async (signal) => {
    try {
      const data = await fetchReviewsDashboard(signal);
      if (signal?.aborted) return;
      setDashboard({
        role: data?.role || "customer",
        summary: data?.summary || { average_rating: 0, total_reviews: 0 },
        pending_bookings: Array.isArray(data?.pending_bookings) ? data.pending_bookings : [],
        reviews: Array.isArray(data?.reviews) ? data.reviews : [],
      });
      setError("");
    } catch (err) {
      if (!signal?.aborted && err.name !== "AbortError") {
        setError(err.message || "Could not load reviews.");
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    async function loadInitial() {
      try {
        const data = await fetchReviewsDashboard(controller.signal);
        if (controller.signal.aborted) return;
        setDashboard({
          role: data?.role || "customer",
          summary: data?.summary || { average_rating: 0, total_reviews: 0 },
          pending_bookings: Array.isArray(data?.pending_bookings) ? data.pending_bookings : [],
          reviews: Array.isArray(data?.reviews) ? data.reviews : [],
        });
        setError("");
      } catch (err) {
        if (!controller.signal.aborted && err.name !== "AbortError") {
          setError(err.message || "Could not load reviews.");
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void loadInitial();
    return () => controller.abort();
  }, []);

  function getDraft(bookingId) {
    return drafts[bookingId] || { rating: 5, comment: "" };
  }

  function updateDraft(bookingId, patch) {
    setDrafts((prev) => ({
      ...prev,
      [bookingId]: { ...(prev[bookingId] || { rating: 5, comment: "" }), ...patch },
    }));
  }

  async function handleSubmitReview(e, bookingId) {
    e.preventDefault();
    const { rating, comment } = getDraft(bookingId);
    const trimmed = comment.trim();
    if (!trimmed) {
      setError("Please write a review comment before submitting.");
      return;
    }

    setBusyKey(`create-${bookingId}`);
    setError("");
    setNotice("");
    try {
      await submitBookingReview(bookingId, rating, trimmed);
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[bookingId];
        return next;
      });
      setNotice("Your review has been submitted.");
      await refreshDashboard();
    } catch (err) {
      setError(err.message || "Could not submit review.");
    } finally {
      setBusyKey("");
    }
  }

  function startEditReview(review) {
    setEditingReviewId(review.review_id);
    setEditRating(review.rating);
    setEditComment(review.comment);
    setError("");
    setNotice("");
  }

  async function handleSaveReviewEdit(e, reviewId) {
    e.preventDefault();
    const trimmed = editComment.trim();
    if (!trimmed) {
      setError("Review comment cannot be empty.");
      return;
    }

    setBusyKey(`edit-${reviewId}`);
    setError("");
    setNotice("");
    try {
      await updateCustomerReview(reviewId, editRating, trimmed);
      setEditingReviewId("");
      setNotice("Review updated.");
      await refreshDashboard();
    } catch (err) {
      setError(err.message || "Could not update review.");
    } finally {
      setBusyKey("");
    }
  }

  async function handleDeleteReview(reviewId) {
    setBusyKey(`del-${reviewId}`);
    setError("");
    setNotice("");
    try {
      await deleteCustomerReview(reviewId);
      if (editingReviewId === reviewId) setEditingReviewId("");
      setNotice("Review deleted.");
      await refreshDashboard();
    } catch (err) {
      setError(err.message || "Could not delete review.");
    } finally {
      setBusyKey("");
    }
  }

  function openReplyForm(review, mode) {
    setActiveReplyReviewId(review.review_id);
    setReplyMode(mode);
    setReplyText(mode === "edit" && review.reply ? review.reply.body : "");
    setError("");
    setNotice("");
  }

  async function handleSaveReply(e, reviewId) {
    e.preventDefault();
    const trimmed = replyText.trim();
    if (!trimmed) {
      setError("Response text cannot be empty.");
      return;
    }

    setBusyKey(`reply-${reviewId}`);
    setError("");
    setNotice("");
    try {
      if (replyMode === "edit") {
        await updateReviewReply(reviewId, trimmed);
        setNotice("Response updated.");
      } else {
        await submitReviewReply(reviewId, trimmed);
        setNotice("Response posted.");
      }
      setActiveReplyReviewId("");
      setReplyText("");
      await refreshDashboard();
    } catch (err) {
      setError(err.message || "Could not save response.");
    } finally {
      setBusyKey("");
    }
  }

  async function handleDeleteReply(reviewId) {
    setBusyKey(`del-reply-${reviewId}`);
    setError("");
    setNotice("");
    try {
      await deleteReviewReply(reviewId);
      if (activeReplyReviewId === reviewId) setActiveReplyReviewId("");
      setNotice("Response deleted.");
      await refreshDashboard();
    } catch (err) {
      setError(err.message || "Could not delete response.");
    } finally {
      setBusyKey("");
    }
  }

  const summary = dashboard.summary || { average_rating: 0, total_reviews: 0 };

  return (
    <div className="rev-page">
      <header className="rev-header">
        <h1>{isProvider ? "Ratings & Reviews" : "My Reviews & Ratings"}</h1>
        <p>
          {isProvider
            ? "Track your average customer rating, total reviews, and respond to client feedback."
            : "Rate completed services from 1 to 5 stars, share written feedback, and manage your reviews."}
        </p>
      </header>

      <section className="rev-summary-grid" aria-label="Review summary metrics">
        <div className="rev-stat-card">
          <span className="rev-stat-label">
            {isProvider ? "Average Provider Rating" : "Average Rating Given"}
          </span>
          <div className="rev-stat-value-row">
            <strong className="rev-stat-value">
              {summary.total_reviews > 0 ? summary.average_rating.toFixed(2) : "—"}
            </strong>
            <StarRatingDisplay value={summary.average_rating} />
          </div>
        </div>

        <div className="rev-stat-card">
          <span className="rev-stat-label">
            {isProvider ? "Total Reviews Received" : "Total Reviews Submitted"}
          </span>
          <strong className="rev-stat-value">{summary.total_reviews}</strong>
        </div>

        {!isProvider && (
          <div className="rev-stat-card">
            <span className="rev-stat-label">Completed Services to Review</span>
            <strong className="rev-stat-value">{dashboard.pending_bookings.length}</strong>
          </div>
        )}
      </section>

      {notice && (
        <div className="rev-alert rev-alert--success" role="status" aria-live="polite">
          {notice}
        </div>
      )}
      {error && (
        <div className="rev-alert rev-alert--error" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <p className="rev-muted" role="status">Loading reviews...</p>
      ) : (
        <>
          {!isProvider && (
            <section className="rev-section" aria-label="Completed bookings ready for review">
              <div className="rev-section__head">
                <h2>Completed Bookings Awaiting Your Review</h2>
                <span className="rev-count-pill">{dashboard.pending_bookings.length}</span>
              </div>

              {dashboard.pending_bookings.length === 0 ? (
                <div className="rev-empty-card">
                  <p className="rev-muted">
                    You have reviewed all your completed services. Once a new service is completed,
                    you can rate and review it here.
                  </p>
                </div>
              ) : (
                <div className="rev-list">
                  {dashboard.pending_bookings.map((booking) => {
                    const draft = getDraft(booking.booking_id);
                    const isSaving = busyKey === `create-${booking.booking_id}`;
                    return (
                      <form
                        key={booking.booking_id}
                        className="rev-card rev-form-card"
                        onSubmit={(e) => handleSubmitReview(e, booking.booking_id)}
                      >
                        <div className="rev-card__top">
                          <div>
                            <h3>{booking.provider_name}</h3>
                            <p className="rev-meta">
                              {booking.service_names?.length
                                ? booking.service_names.join(", ")
                                : "Completed Service"}{" "}
                              · {formatDateLabel(booking.appointment_date)}
                            </p>
                          </div>
                          <span className="rev-status-badge">Completed</span>
                        </div>

                        <div className="rev-field">
                          <span className="rev-field__label">Your Rating</span>
                          <StarRatingInput
                            value={draft.rating}
                            onChange={(stars) => updateDraft(booking.booking_id, { rating: stars })}
                            labelPrefix={`Rating for ${booking.provider_name}`}
                          />
                        </div>

                        <div className="rev-field">
                          <label
                            htmlFor={`review-comment-${booking.booking_id}`}
                            className="rev-field__label"
                          >
                            Written Review
                          </label>
                          <textarea
                            id={`review-comment-${booking.booking_id}`}
                            rows={3}
                            maxLength={2000}
                            value={draft.comment}
                            onChange={(e) =>
                              updateDraft(booking.booking_id, { comment: e.target.value })
                            }
                            placeholder="Share how the service went..."
                            disabled={isSaving}
                          />
                        </div>

                        <div className="rev-actions">
                          <button
                            type="submit"
                            className="rev-btn rev-btn--primary"
                            disabled={busyKey !== "" || !draft.comment.trim()}
                          >
                            {isSaving ? "Submitting..." : "Submit Review"}
                          </button>
                        </div>
                      </form>
                    );
                  })}
                </div>
              )}
            </section>
          )}

          <section className="rev-section" aria-label="Submitted reviews">
            <div className="rev-section__head">
              <h2>{isProvider ? "Customer Feedback" : "Your Submitted Reviews"}</h2>
              <span className="rev-count-pill">{dashboard.reviews.length}</span>
            </div>

            {dashboard.reviews.length === 0 ? (
              <div className="rev-empty-card">
                <p className="rev-muted">
                  {isProvider
                    ? "No customer reviews yet. Completed jobs reviewed by customers will appear here."
                    : "You have not submitted any reviews yet."}
                </p>
              </div>
            ) : (
              <div className="rev-list">
                {dashboard.reviews.map((review) => {
                  const isEditing = editingReviewId === review.review_id;
                  const isEditingReply = activeReplyReviewId === review.review_id;
                  const wasEdited = review.updated_at && review.updated_at !== review.created_at;

                  return (
                    <article key={review.review_id} className="rev-card">
                      <div className="rev-card__top">
                        <div>
                          <h3>{isProvider ? review.customer_name : review.provider_name}</h3>
                          <p className="rev-meta">
                            {review.service_names?.length
                              ? review.service_names.join(", ")
                              : "Service Booking"}{" "}
                            {review.appointment_date
                              ? `· ${formatDateLabel(review.appointment_date)}`
                              : ""}
                          </p>
                        </div>

                        <div className="rev-rating-meta">
                          <StarRatingDisplay value={review.rating} />
                          <span className="rev-rating-number">{review.rating}/5</span>
                        </div>
                      </div>

                      {!isProvider && (
                        <p className="rev-provider-score">
                          Provider overall rating: <strong>{review.provider_average_rating.toFixed(2)} / 5</strong> (
                          {review.provider_total_reviews}{" "}
                          {review.provider_total_reviews === 1 ? "review" : "reviews"})
                        </p>
                      )}

                      {isEditing ? (
                        <form
                          className="rev-inline-form"
                          onSubmit={(e) => handleSaveReviewEdit(e, review.review_id)}
                        >
                          <StarRatingInput
                            value={editRating}
                            onChange={setEditRating}
                            labelPrefix="Edit"
                          />
                          <textarea
                            rows={3}
                            maxLength={2000}
                            value={editComment}
                            onChange={(e) => setEditComment(e.target.value)}
                            aria-label="Edit written review"
                          />
                          <div className="rev-actions">
                            <button
                              type="submit"
                              className="rev-btn rev-btn--primary"
                              disabled={busyKey !== "" || !editComment.trim()}
                            >
                              {busyKey === `edit-${review.review_id}` ? "Saving..." : "Save Changes"}
                            </button>
                            <button
                              type="button"
                              className="rev-btn rev-btn--outline"
                              onClick={() => setEditingReviewId("")}
                            >
                              Cancel
                            </button>
                          </div>
                        </form>
                      ) : (
                        <>
                          <p className="rev-comment">{review.comment}</p>
                          <p className="rev-timestamp">
                            Submitted {formatDateLabel(review.created_at)}
                            {wasEdited ? ` · Edited ${formatDateLabel(review.updated_at)}` : ""}
                          </p>
                        </>
                      )}

                      {!isProvider && !isEditing && (
                        <div className="rev-actions">
                          <button
                            type="button"
                            className="rev-btn rev-btn--outline"
                            disabled={busyKey !== ""}
                            onClick={() => startEditReview(review)}
                          >
                            Edit Review
                          </button>
                          <button
                            type="button"
                            className="rev-btn rev-btn--danger"
                            disabled={busyKey !== ""}
                            onClick={() => handleDeleteReview(review.review_id)}
                          >
                            {busyKey === `del-${review.review_id}` ? "Deleting..." : "Delete Review"}
                          </button>
                        </div>
                      )}

                      {review.reply && !isEditingReply && (
                        <div className="rev-reply-box">
                          <div className="rev-reply-box__head">
                            <strong>{review.provider_name} responded</strong>
                            <span className="rev-timestamp">
                              {formatDateLabel(review.reply.updated_at || review.reply.created_at)}
                            </span>
                          </div>
                          <p className="rev-reply-box__body">{review.reply.body}</p>

                          {isProvider && (
                            <div className="rev-actions">
                              <button
                                type="button"
                                className="rev-btn rev-btn--outline"
                                disabled={busyKey !== ""}
                                onClick={() => openReplyForm(review, "edit")}
                              >
                                Edit Response
                              </button>
                              <button
                                type="button"
                                className="rev-btn rev-btn--danger"
                                disabled={busyKey !== ""}
                                onClick={() => handleDeleteReply(review.review_id)}
                              >
                                {busyKey === `del-reply-${review.review_id}`
                                  ? "Deleting..."
                                  : "Delete Response"}
                              </button>
                            </div>
                          )}
                        </div>
                      )}

                      {isProvider && !review.reply && !isEditingReply && (
                        <div className="rev-actions">
                          <button
                            type="button"
                            className="rev-btn rev-btn--primary"
                            disabled={busyKey !== ""}
                            onClick={() => openReplyForm(review, "create")}
                          >
                            Respond to Review
                          </button>
                        </div>
                      )}

                      {isProvider && isEditingReply && (
                        <form
                          className="rev-inline-form rev-reply-form"
                          onSubmit={(e) => handleSaveReply(e, review.review_id)}
                        >
                          <label
                            htmlFor={`reply-input-${review.review_id}`}
                            className="rev-field__label"
                          >
                            {replyMode === "edit" ? "Edit Your Response" : "Write Your Response"}
                          </label>
                          <textarea
                            id={`reply-input-${review.review_id}`}
                            rows={3}
                            maxLength={2000}
                            value={replyText}
                            onChange={(e) => setReplyText(e.target.value)}
                            placeholder="Write a helpful response to this customer..."
                          />
                          <div className="rev-actions">
                            <button
                              type="submit"
                              className="rev-btn rev-btn--primary"
                              disabled={busyKey !== "" || !replyText.trim()}
                            >
                              {busyKey === `reply-${review.review_id}` ? "Saving..." : "Save Response"}
                            </button>
                            <button
                              type="button"
                              className="rev-btn rev-btn--outline"
                              onClick={() => {
                                setActiveReplyReviewId("");
                                setReplyText("");
                              }}
                            >
                              Cancel
                            </button>
                          </div>
                        </form>
                      )}
                    </article>
                  );
                })}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
