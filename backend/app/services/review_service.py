from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


def _clean_text(raw: str, label: str) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail=f"{label} cannot be empty.")
    return cleaned


async def _fetch_provider_metrics_map(db: AsyncSession, provider_ids: list[UUID]) -> dict[str, dict]:
    unique_ids = list(dict.fromkeys(provider_ids))
    if not unique_ids:
        return {}
    rows = (
        await db.execute(
            text("""
                SELECT
                    provider_id,
                    COALESCE(ROUND(AVG(rating)::numeric, 2), 0) AS average_rating,
                    COUNT(*) AS total_reviews
                FROM reviews
                WHERE provider_id = ANY(CAST(:provider_ids AS uuid[]))
                GROUP BY provider_id
            """),
            {"provider_ids": unique_ids},
        )
    ).mappings().all()
    return {
        str(r["provider_id"]): {
            "average_rating": float(r["average_rating"] or 0),
            "total_reviews": int(r["total_reviews"] or 0),
        }
        for r in rows
    }


async def _fetch_provider_metrics(db: AsyncSession, provider_id: UUID) -> dict:
    metrics_map = await _fetch_provider_metrics_map(db, [provider_id])
    return metrics_map.get(str(provider_id), {"average_rating": 0.0, "total_reviews": 0})


# -- review: SELECT query for loading submitted reviews
async def _fetch_review_rows(db: AsyncSession, *, where_clause: str, params: dict) -> list[dict]:
    result = await db.execute(
        text(f"""
            SELECT
                r.review_id,
                r.booking_id,
                r.customer_id,
                r.provider_id,
                r.rating,
                r.comment,
                r.created_at,
                r.updated_at,
                c.name AS customer_name,
                p.name AS provider_name,
                b.appointment_date,
                COALESCE(
                    ARRAY_AGG(DISTINCT s.service_name ORDER BY s.service_name)
                    FILTER (WHERE s.service_name IS NOT NULL),
                    ARRAY[]::VARCHAR[]
                ) AS service_names,
                rr.reply_id,
                rr.body AS reply_body,
                rr.created_at AS reply_created_at,
                rr.updated_at AS reply_updated_at
            FROM reviews r
            JOIN customers c ON c.id = r.customer_id
            JOIN providers p ON p.id = r.provider_id
            LEFT JOIN bookings b ON b.booking_id = r.booking_id
            LEFT JOIN booking_items bi ON bi.booking_id = r.booking_id
            LEFT JOIN services s ON s.service_id = bi.service_id
            LEFT JOIN review_replies rr ON rr.review_id = r.review_id
            WHERE {where_clause}
            GROUP BY
                r.review_id, r.booking_id, r.customer_id, r.provider_id,
                r.rating, r.comment, r.created_at, r.updated_at,
                c.name, p.name, b.appointment_date,
                rr.reply_id, rr.body, rr.created_at, rr.updated_at
            ORDER BY r.created_at DESC
        """),
        params,
    )
    return [dict(row) for row in result.mappings().all()]


# -- review: Maps a review SQL row into API response dictionary
def _format_review(row: dict, metrics: dict | None = None) -> dict:
    reply = None
    if row["reply_id"] is not None:
        reply = {
            "reply_id": row["reply_id"],
            "review_id": row["review_id"],
            "provider_id": row["provider_id"],
            "body": row["reply_body"],
            "created_at": row["reply_created_at"],
            "updated_at": row["reply_updated_at"],
        }

    m = metrics or {"average_rating": 0.0, "total_reviews": 0}
    return {
        "review_id": row["review_id"],
        "booking_id": row["booking_id"],
        "customer_id": row["customer_id"],
        "customer_name": row["customer_name"],
        "provider_id": row["provider_id"],
        "provider_name": row["provider_name"],
        "appointment_date": row["appointment_date"],
        "service_names": list(row["service_names"] or []),
        "rating": int(row["rating"]),
        "comment": row["comment"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "reply": reply,
        "provider_average_rating": m["average_rating"],
        "provider_total_reviews": m["total_reviews"],
    }


async def _load_single_formatted_review(db: AsyncSession, review_id: UUID) -> dict:
    rows = await _fetch_review_rows(db, where_clause="r.review_id = :review_id", params={"review_id": str(review_id)})
    if not rows:
        raise HTTPException(status_code=404, detail="Review not found.")
    row = rows[0]
    metrics = await _fetch_provider_metrics(db, row["provider_id"])
    return _format_review(row, metrics)


async def _require_review_owner(
    db: AsyncSession, review_id: UUID, expected_role: str, user_id: UUID
) -> dict:
    row = (
        await db.execute(
            text("""
                SELECT r.review_id, r.booking_id, r.customer_id, r.provider_id, rr.reply_id
                FROM reviews r
                LEFT JOIN review_replies rr ON rr.review_id = r.review_id
                WHERE r.review_id = :review_id
            """),
            {"review_id": str(review_id)},
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Review not found.")

    owner_col = "customer_id" if expected_role == "customer" else "provider_id"
    if str(row[owner_col]) != str(user_id):
        raise HTTPException(status_code=403, detail="You are not authorized to modify this review.")
    return dict(row)


async def _pending_review_bookings(db: AsyncSession, user_id: UUID) -> list[dict]:
    """List completed customer bookings that have no review yet."""
    pending_rows = (
        await db.execute(
            text("""
                SELECT
                    b.booking_id,
                    b.provider_id,
                    p.name AS provider_name,
                    b.appointment_date,
                    b.slot_numbers,
                    COALESCE(
                        ARRAY_AGG(s.service_name ORDER BY s.service_name)
                        FILTER (WHERE s.service_name IS NOT NULL),
                        ARRAY[]::VARCHAR[]
                    ) AS service_names
                FROM bookings b
                JOIN providers p ON p.id = b.provider_id
                LEFT JOIN booking_items bi ON bi.booking_id = b.booking_id
                LEFT JOIN services s ON s.service_id = bi.service_id
                LEFT JOIN reviews r ON r.booking_id = b.booking_id
                WHERE b.customer_id = :user_id
                  AND b.status = 'completed'
                  AND r.review_id IS NULL
                GROUP BY b.booking_id, b.provider_id, p.name, b.appointment_date, b.slot_numbers
                ORDER BY b.appointment_date DESC, b.created_at DESC
            """),
            {"user_id": str(user_id)},
        )
    ).mappings().all()
    return [dict(row) for row in pending_rows]


async def get_review_dashboard(current_user: dict, db: AsyncSession) -> dict:
    """Return role-appropriate review summary, pending completed bookings, and reviews list."""
    role = current_user["role"]
    user_id = current_user["user_id"]
    if role not in ("customer", "provider"):
        raise HTTPException(status_code=403, detail="Only customers and providers can access reviews.")

    if role == "customer":
        pending_bookings = await _pending_review_bookings(db, user_id)
        review_rows = await _fetch_review_rows(
            db, where_clause="r.customer_id = :user_id", params={"user_id": str(user_id)}
        )
        metrics_map = await _fetch_provider_metrics_map(db, [r["provider_id"] for r in review_rows])
        formatted_reviews = [
            _format_review(r, metrics_map.get(str(r["provider_id"])))
            for r in review_rows
        ]
        total_given = len(formatted_reviews)
        avg_given = round(sum(r["rating"] for r in formatted_reviews) / total_given, 2) if total_given else 0.0

        return {
            "role": "customer",
            "summary": {"average_rating": avg_given, "total_reviews": total_given},
            "pending_bookings": pending_bookings,
            "reviews": formatted_reviews,
        }

    # Provider dashboard view
    review_rows = await _fetch_review_rows(
        db, where_clause="r.provider_id = :user_id", params={"user_id": str(user_id)}
    )
    metrics = await _fetch_provider_metrics(db, user_id)
    return {
        "role": "provider",
        "summary": metrics,
        "pending_bookings": [],
        "reviews": [_format_review(r, metrics) for r in review_rows],
    }


async def get_provider_reviews(provider_id: UUID, db: AsyncSession) -> dict:
    """Return calculated average rating, total review count, and reviews for a provider."""
    exists = (
        await db.execute(text("SELECT 1 FROM providers WHERE id = :id"), {"id": str(provider_id)})
    ).scalar_one_or_none()
    if exists is None:
        raise HTTPException(status_code=404, detail="Provider not found.")

    metrics = await _fetch_provider_metrics(db, provider_id)
    review_rows = await _fetch_review_rows(
        db, where_clause="r.provider_id = :provider_id", params={"provider_id": str(provider_id)}
    )
    return {
        "provider_id": provider_id,
        "average_rating": metrics["average_rating"],
        "total_reviews": metrics["total_reviews"],
        "reviews": [_format_review(r, metrics) for r in review_rows],
    }


async def create_review(
    booking_id: UUID,
    rating: int,
    comment: str,
    current_user: dict,
    db: AsyncSession,
) -> dict:
    """Submit a 1-5 star review and written feedback for a completed booking."""
    if current_user["role"] != "customer":
        raise HTTPException(status_code=403, detail="Only customers can submit reviews.")

    cleaned_comment = _clean_text(comment, "Review comment")
    customer_id = current_user["user_id"]

    booking = (
        await db.execute(
            text("SELECT booking_id, customer_id, provider_id, status FROM bookings WHERE booking_id = :id"),
            {"id": str(booking_id)},
        )
    ).mappings().first()
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found.")
    if str(booking["customer_id"]) != str(customer_id):
        raise HTTPException(status_code=403, detail="You can only review your own bookings.")
    if booking["status"] != "completed":
        raise HTTPException(status_code=409, detail="You can only review a completed service.")

    duplicate = (
        await db.execute(
            text("SELECT review_id FROM reviews WHERE booking_id = :id"),
            {"id": str(booking_id)},
        )
    ).scalar_one_or_none()
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="You have already submitted a review for this booking.")

    # -- review: Inserts new review row into PostgreSQL
    now = datetime.now(timezone.utc)
    try:
        review_id = (
            await db.execute(
                text("""
                    INSERT INTO reviews (booking_id, customer_id, provider_id, rating, comment, created_at, updated_at)
                    VALUES (:booking_id, :customer_id, :provider_id, :rating, :comment, :now, :now)
                    RETURNING review_id
                """),
                {
                    "booking_id": str(booking["booking_id"]),
                    "customer_id": str(customer_id),
                    "provider_id": str(booking["provider_id"]),
                    "rating": rating,
                    "comment": cleaned_comment,
                    "now": now,
                },
            )
        ).scalar_one()
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="You have already submitted a review for this booking.")

    return await _load_single_formatted_review(db, review_id)


async def update_review(
    review_id: UUID,
    rating: int,
    comment: str,
    current_user: dict,
    db: AsyncSession,
) -> dict:
    """Update the customer's own rating and written review."""
    if current_user["role"] != "customer":
        raise HTTPException(status_code=403, detail="Only customers can update reviews.")

    cleaned_comment = _clean_text(comment, "Review comment")
    await _require_review_owner(db, review_id, "customer", current_user["user_id"])

    # -- review: Updates existing review columns in PostgreSQL
    await db.execute(
        text("""
            UPDATE reviews
            SET rating = :rating, comment = :comment, updated_at = :now
            WHERE review_id = :review_id
        """),
        {
            "rating": rating,
            "comment": cleaned_comment,
            "now": datetime.now(timezone.utc),
            "review_id": str(review_id),
        },
    )
    await db.commit()
    return await _load_single_formatted_review(db, review_id)


async def delete_review(review_id: UUID, current_user: dict, db: AsyncSession) -> dict:
    """Delete the customer's own review."""
    if current_user["role"] != "customer":
        raise HTTPException(status_code=403, detail="Only customers can delete reviews.")

    await _require_review_owner(db, review_id, "customer", current_user["user_id"])
    await db.execute(text("DELETE FROM reviews WHERE review_id = :review_id"), {"review_id": str(review_id)})
    await db.commit()
    return {"deleted": True, "review_id": review_id, "message": "Review deleted."}


async def create_reply(review_id: UUID, body: str, current_user: dict, db: AsyncSession) -> dict:
    """Allow a provider to respond to a customer review on their service."""
    if current_user["role"] != "provider":
        raise HTTPException(status_code=403, detail="Only providers can respond to reviews.")

    cleaned_body = _clean_text(body, "Response")
    row = await _require_review_owner(db, review_id, "provider", current_user["user_id"])
    if row["reply_id"] is not None:
        raise HTTPException(status_code=409, detail="You have already responded to this review.")

    now = datetime.now(timezone.utc)
    try:
        await db.execute(
            text("""
                INSERT INTO review_replies (review_id, provider_id, body, created_at, updated_at)
                VALUES (:review_id, :provider_id, :body, :now, :now)
            """),
            {
                "review_id": str(review_id),
                "provider_id": str(current_user["user_id"]),
                "body": cleaned_body,
                "now": now,
            },
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="You have already responded to this review.")

    return await _load_single_formatted_review(db, review_id)


async def update_reply(review_id: UUID, body: str, current_user: dict, db: AsyncSession) -> dict:
    """Allow a provider to edit their own response."""
    if current_user["role"] != "provider":
        raise HTTPException(status_code=403, detail="Only providers can edit responses.")

    cleaned_body = _clean_text(body, "Response")
    row = await _require_review_owner(db, review_id, "provider", current_user["user_id"])
    if row["reply_id"] is None:
        raise HTTPException(status_code=404, detail="No response found to update.")

    await db.execute(
        text("""
            UPDATE review_replies
            SET body = :body, updated_at = :now
            WHERE review_id = :review_id
        """),
        {"body": cleaned_body, "now": datetime.now(timezone.utc), "review_id": str(review_id)},
    )
    await db.commit()
    return await _load_single_formatted_review(db, review_id)


async def delete_reply(review_id: UUID, current_user: dict, db: AsyncSession) -> dict:
    """Allow a provider to delete their own response."""
    if current_user["role"] != "provider":
        raise HTTPException(status_code=403, detail="Only providers can delete responses.")

    row = await _require_review_owner(db, review_id, "provider", current_user["user_id"])
    if row["reply_id"] is None:
        raise HTTPException(status_code=404, detail="No response found to delete.")

    await db.execute(text("DELETE FROM review_replies WHERE review_id = :review_id"), {"review_id": str(review_id)})
    await db.commit()
    return await _load_single_formatted_review(db, review_id)
