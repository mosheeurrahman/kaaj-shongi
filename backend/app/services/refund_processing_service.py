from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import refund_service, stripe_refund_service
from app.services.payment_service import PARTIAL_REFUND_LIMIT_SQL, stripe_retry_window_closed
from app.services.provider_earnings_service import record_refund
from app.services.stripe_checkout_service import sandbox_key
from app.services.settlement_service import finalize_settlement


async def process_request(db: AsyncSession, request_id: UUID):
    async with db.begin():
        await refund_service.lock_refund_booking(db, request_id)
        request = await refund_service.get_refund_request(db, request_id)
        if request["status"] == "succeeded":
            return request
        if request["status"] not in ("approved", "processing", "failed"):
            raise HTTPException(409, "Approve this refund request before processing it.")
        key = sandbox_key()
        attempt = await reserve_refund(db, request)

    # Save the attempt before calling Stripe so a timeout or webhook can use the same ID.
    refund = await stripe_refund_service.send_refund(key, attempt)
    async with db.begin():
        await refund_service.lock_refund_booking(db, request_id)
        current_attempt = await load_attempt(db, attempt["booking_id"], attempt["id"])
        await save_refund_result(db, current_attempt, refund)
        return await refund_service.get_refund_request(db, request_id)


async def reserve_refund(db: AsyncSession, request):
    request_id = request["id"]
    payment_intent = await refund_service.verified_payment_intent(db, request["payment_id"])
    if not payment_intent:
        raise HTTPException(409, "This booking has no verified Stripe payment to refund.")

    allowed = await db.scalar(text(f"""
        SELECT CASE
            WHEN d.resolution = 'partial_refund'
                THEN :amount < p.total_amount_poisha AND :amount <= {PARTIAL_REFUND_LIMIT_SQL}
            ELSE :amount = p.total_amount_poisha
        END
        FROM payments p
        JOIN refund_requests r ON r.payment_id = p.id
        LEFT JOIN booking_disputes d ON d.dispute_id = r.dispute_id
        WHERE r.id = :id
          AND (r.dispute_id IS NULL OR (
              d.status = 'refund_pending' AND d.resolution IN ('partial_refund', 'full_refund')
          ))
          AND NOT EXISTS (
              SELECT FROM transactions t
              WHERE t.payment_id = p.id AND t.kind = 'refund'
                AND (t.status = 'succeeded' OR (t.status = 'pending' AND t.refund_request_id <> r.id))
          )
    """), {"id": request_id, "amount": request["amount_poisha"]})
    if not allowed:
        raise HTTPException(409, "Refund conflicts with the saved payment or settlement.")
    if request["status"] == "processing":
        attempt_id = await db.scalar(text("""
            SELECT id FROM transactions
            WHERE refund_request_id = :request_id AND kind = 'refund' AND status = 'pending'
        """), {"request_id": request_id})
        if attempt_id is None:
            raise HTTPException(409, "This refund is awaiting reconciliation.")
        attempt = await load_attempt(db, request["booking_id"], attempt_id)
        if not attempt["stripe_refund_id"] and stripe_retry_window_closed(attempt["created_at"]):
            raise HTTPException(409, "Check the refund in Stripe before retrying this attempt.")
        return attempt

    active_id = await refund_service.active_request_id(db, request["payment_id"])
    if active_id not in (None, request_id):
        raise HTTPException(409, "Another refund request is already active for this payment.")
    await db.execute(text("""
        UPDATE refund_requests SET status = 'processing', updated_at = clock_timestamp()
        WHERE id = :request_id
    """), {"request_id": request_id})
    attempt_id = await db.scalar(text("""
        INSERT INTO transactions (payment_id, refund_request_id, kind, currency, amount_poisha)
        VALUES (:payment_id, :request_id, 'refund', :currency, :amount_poisha)
        RETURNING id
    """), {
        "payment_id": request["payment_id"], "request_id": request_id,
        "currency": request["currency"], "amount_poisha": request["amount_poisha"],
    })
    return await load_attempt(db, request["booking_id"], attempt_id)


async def load_attempt(db: AsyncSession, booking_id: UUID, attempt_id: UUID):
    result = await db.execute(text("""
        SELECT refund.*, payments.booking_id, payments.status AS payment_status,
               request.status AS request_status, request.dispute_id, payments.total_amount_poisha,
               checkout.stripe_payment_intent_id AS original_payment_intent_id
        FROM transactions AS refund
        JOIN payments ON payments.id = refund.payment_id
        JOIN refund_requests AS request ON request.id = refund.refund_request_id
        JOIN transactions AS checkout ON checkout.payment_id = payments.id
            AND checkout.kind = 'checkout' AND checkout.status = 'succeeded'
        WHERE refund.id = :attempt_id AND refund.kind = 'refund' AND payments.booking_id = :booking_id
    """), {"booking_id": booking_id, "attempt_id": attempt_id})
    return result.mappings().one_or_none()


async def process_refund_event(db: AsyncSession, booking_id: UUID, attempt_id: UUID, event: dict, payload: dict) -> bool:
    request_id = await db.scalar(text("""
        SELECT transactions.refund_request_id FROM transactions
        JOIN payments ON payments.id = transactions.payment_id
        WHERE transactions.id = :attempt_id AND transactions.kind = 'refund'
          AND payments.booking_id = :booking_id
    """), {"booking_id": booking_id, "attempt_id": attempt_id})
    if request_id is None:
        return False
    await refund_service.lock_refund_booking(db, request_id)
    attempt = await load_attempt(db, booking_id, attempt_id)
    refund = stripe_refund_service.verify_refund(payload, attempt, 409)
    await save_refund_result(db, attempt, refund, event_id=event["id"])
    return True


async def save_refund_result(db: AsyncSession, attempt, refund: stripe_refund_service.StripeRefund, event_id=None):
    if attempt["stripe_refund_id"] not in (None, refund.id):
        raise HTTPException(409, "Stripe refund does not match the saved refund reference.")
    if attempt["status"] != "pending" or attempt["request_status"] != "processing":
        return
    transaction_status = "pending"
    request_status = "processing"
    error_message = None
    if refund.status == "succeeded":
        transaction_status = "succeeded"
        request_status = "succeeded"
    elif refund.status == "failed" or refund.status == "canceled":
        transaction_status = "failed"
        if refund.status == "canceled":
            transaction_status = "cancelled"
        request_status = "failed"
        error_message = "Stripe did not complete the refund."

    await db.execute(text("""
        UPDATE transactions SET status = :status, stripe_refund_id = :stripe_refund_id,
            last_error_message = :error_message, updated_at = clock_timestamp()
        WHERE id = :attempt_id
    """), {
        "status": transaction_status, "stripe_refund_id": refund.id,
        "error_message": error_message, "attempt_id": attempt["id"],
    })
    await db.execute(text("""
        UPDATE refund_requests SET status = :status, updated_at = clock_timestamp()
        WHERE id = :request_id
    """), {"status": request_status, "request_id": attempt["refund_request_id"]})
    if request_status == "succeeded":
        await mark_payment_refunded(db, attempt, event_id)


async def mark_payment_refunded(db: AsyncSession, attempt, event_id):
    if attempt["payment_status"] != "paid":
        raise HTTPException(409, "The booking payment is no longer awaiting this refund.")
    status = "refunded" if attempt["amount_poisha"] == attempt["total_amount_poisha"] else "partially_refunded"
    await db.execute(text("""
        UPDATE payments SET status = :status, updated_at = clock_timestamp()
        WHERE id = :payment_id
    """), {"payment_id": attempt["payment_id"], "status": status})
    await db.execute(text("""
        INSERT INTO payment_status_history (payment_id, previous_status, new_status, source, stripe_event_id)
        VALUES (:payment_id, 'paid', :status, 'stripe', :event_id)
    """), {"payment_id": attempt["payment_id"], "event_id": event_id, "status": status})
    if attempt["dispute_id"]:
        await finalize_settlement(db, attempt["dispute_id"])
    else:
        await record_refund(db, attempt["payment_id"])
