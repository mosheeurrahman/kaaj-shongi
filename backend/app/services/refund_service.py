from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.schemas.payment_schema import ReviewRefundRequest
from app.services import checkout_service, payment_service


REFUND_REQUEST_QUERY = """
    SELECT refund_requests.*, payments.booking_id, payments.status AS payment_status,
           payments.total_amount_poisha AS amount_poisha, payments.currency
    FROM refund_requests JOIN payments ON payments.id = refund_requests.payment_id
"""


async def get_refund_request(db: AsyncSession, request_id: UUID):
    result = await db.execute(text(REFUND_REQUEST_QUERY + """
        WHERE refund_requests.id = :request_id
    """), {"request_id": request_id})
    request = result.mappings().one_or_none()
    if request is None:
        raise HTTPException(404, "Refund request was not found.")
    return request


async def lock_refund_booking(db: AsyncSession, request_id: UUID) -> UUID:
    booking_id = await db.scalar(text("""
        SELECT bookings.booking_id
        FROM bookings
        JOIN payments ON payments.booking_id = bookings.booking_id
        JOIN refund_requests ON refund_requests.payment_id = payments.id
        WHERE refund_requests.id = :request_id
        FOR UPDATE OF bookings
    """), {"request_id": request_id})
    if booking_id is None:
        raise HTTPException(404, "Refund request was not found.")
    return booking_id


async def active_request_id(db: AsyncSession, payment_id: UUID):
    return await db.scalar(text("""
        SELECT id FROM refund_requests WHERE payment_id = :payment_id
          AND status IN ('pending', 'approved', 'processing', 'succeeded')
    """), {"payment_id": payment_id})


async def verified_payment_intent(db: AsyncSession, payment_id: UUID):
    return await db.scalar(text("""
        SELECT transactions.stripe_payment_intent_id
        FROM transactions JOIN payments ON payments.id = transactions.payment_id
        WHERE payments.id = :payment_id AND payments.status = 'paid'
          AND transactions.kind = 'checkout' AND transactions.status = 'succeeded'
          AND left(transactions.stripe_checkout_session_id, 8) = 'cs_test_'
          AND transactions.amount_poisha = payments.total_amount_poisha
          AND transactions.currency = payments.currency
          AND EXISTS (
              SELECT 1 FROM payment_status_history
              WHERE payment_id = payments.id AND new_status = 'paid'
                AND source = 'stripe' AND stripe_event_id IS NOT NULL
          )
    """), {"payment_id": payment_id})


async def create_customer_request(db: AsyncSession, booking_id: UUID, customer_id: UUID, reason: str):
    async with db.begin():
        await checkout_service.lock_customer_booking(db, booking_id, customer_id)
        booking = await payment_service.load_checkout_booking(db, booking_id, customer_id)
        payment_id = booking["payment_id"]
        if payment_id is None:
            raise HTTPException(409, "Only bookings with a verified Stripe payment are eligible for a refund.")
        request_id = await active_request_id(db, payment_id)
        if request_id is not None:
            return await get_refund_request(db, request_id)
        if not payment_service.booking_ready_for_payment(booking) or not await verified_payment_intent(db, payment_id):
            raise HTTPException(409, "Only completed bookings with a verified Stripe payment are eligible for a refund.")
        request_id = await db.scalar(text("""
            INSERT INTO refund_requests (payment_id, customer_id, reason)
            VALUES (:payment_id, :customer_id, :reason)
            RETURNING id
        """), {"payment_id": payment_id, "customer_id": customer_id, "reason": reason})
        return await get_refund_request(db, request_id)


async def list_customer_requests(db: AsyncSession, booking_id: UUID, customer_id: UUID, page: int, limit: int):
    await payment_service.load_checkout_booking(db, booking_id, customer_id)
    result = await db.execute(text(REFUND_REQUEST_QUERY + """
        WHERE payments.booking_id = :booking_id AND refund_requests.customer_id = :customer_id
        ORDER BY refund_requests.created_at DESC, refund_requests.id DESC
        LIMIT :fetch_count OFFSET :offset
    """), {"booking_id": booking_id, "customer_id": customer_id, "fetch_count": limit + 1, "offset": (page - 1) * limit})
    rows = result.mappings().all()
    return {"items": rows[:limit], "page": page, "limit": limit, "has_more": len(rows) > limit}


async def list_admin_requests(db: AsyncSession, status: str | None, page: int, limit: int):
    result = await db.execute(text(REFUND_REQUEST_QUERY + """
        WHERE CAST(:status AS text) IS NULL OR refund_requests.status = :status
        ORDER BY refund_requests.created_at DESC, refund_requests.id DESC
        LIMIT :fetch_count OFFSET :offset
    """), {"status": status, "fetch_count": limit + 1, "offset": (page - 1) * limit})
    rows = result.mappings().all()
    return {"items": rows[:limit], "page": page, "limit": limit, "has_more": len(rows) > limit}


async def review_request(db: AsyncSession, request_id: UUID, admin_id: UUID, review: ReviewRefundRequest):
    new_status = "rejected"
    if review.decision == "approve":
        new_status = "approved"
    async with db.begin():
        await lock_refund_booking(db, request_id)
        request = await get_refund_request(db, request_id)
        if request["status"] == new_status:
            return request
        if request["status"] != "pending":
            raise HTTPException(409, "Only pending refund requests can be reviewed.")
        await db.execute(text("""
            UPDATE refund_requests
            SET status = :status, reviewed_by = :admin_id, reviewed_at = clock_timestamp(),
                review_note = :note, updated_at = clock_timestamp()
            WHERE id = :request_id
        """), {"status": new_status, "admin_id": str(admin_id), "note": review.review_note, "request_id": request_id})
        return await get_refund_request(db, request_id)

async def queue_dispute_refund(db: AsyncConnection | AsyncSession, booking_id: UUID) -> None:
    # Dispute review and the paid webhook both hold the booking lock before calling this.
    # A referral stays pending until a separate refund approval and processing step.
    await db.execute(text("""
        INSERT INTO refund_requests (payment_id, customer_id, reason)
        SELECT payments.id, disputes.customer_id,
               'Refund referral for dispute ' || CAST(disputes.dispute_id AS text)
        FROM payments
        JOIN public.booking_disputes AS disputes ON disputes.booking_id = payments.booking_id
        JOIN transactions ON transactions.payment_id = payments.id
        WHERE payments.booking_id = :booking_id AND payments.status = 'paid'
          AND disputes.status = 'resolved' AND disputes.resolution = 'refund_referral'
          AND transactions.kind = 'checkout' AND transactions.status = 'succeeded'
          AND transactions.stripe_checkout_session_id IS NOT NULL
          AND transactions.stripe_payment_intent_id IS NOT NULL
          AND transactions.amount_poisha = payments.total_amount_poisha
          AND transactions.currency = payments.currency
          AND EXISTS (
              SELECT 1 FROM payment_status_history
              WHERE payment_id = payments.id AND new_status = 'paid'
                AND source = 'stripe' AND stripe_event_id IS NOT NULL
          )
        ORDER BY disputes.resolved_at DESC, disputes.dispute_id DESC
        LIMIT 1
        ON CONFLICT (payment_id) WHERE status IN ('pending', 'approved', 'processing', 'succeeded')
        DO NOTHING
    """), {"booking_id": booking_id})
