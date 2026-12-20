from urllib.parse import urlparse
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.schemas.booking_request_schema import BookingAccount
from app.schemas.payment_schema import CheckoutSession, CheckoutSummary
from app.services import payment_service, stripe_checkout_service
from app.services.booking_request_service import completion_dispute_state, completion_dispute_error
from app.services.otp_service import invalidate_booking_otp
from app.services.scheduling_service import lock_booking, clock


async def start_checkout(db: AsyncSession, booking_id: UUID, customer_id: UUID, *, intent_id: UUID | None = None) -> CheckoutSession:
    async with db.begin():
        account = BookingAccount(account_type="customer", account_id=customer_id)
        await lock_booking(db, booking_id, account, hide_ownership=True)
        booking = await payment_service.load_checkout_booking(db, booking_id, customer_id)
        if intent_id:
            intent = (await db.execute(text("""
                SELECT status, expires_at > clock_timestamp() AS valid FROM booking_dispute_intents
                WHERE intent_id=:intent AND customer_id=:customer AND booking_id=:booking FOR UPDATE
            """), {"intent": intent_id, "customer": customer_id, "booking": booking_id})).mappings().one_or_none()
            if not intent:
                raise HTTPException(404, "Complaint not found.")
            if booking["booking_status"] != "awaiting_otp" or booking["completion_verified_at"]:
                raise HTTPException(409, "This booking no longer accepts complaints.")
            if intent["status"] == "draft" and intent["valid"]:
                if booking["payment_status"] != "unpaid" or completion_dispute_error(await completion_dispute_state(db, booking_id)):
                    raise HTTPException(409, "Another checkout or dispute already exists.")
            elif intent["status"] != "checkout_pending" or booking["dispute_intent_id"] != intent_id:
                raise HTTPException(409, "This checkout is no longer available.")
        summary = payment_service.build_checkout_summary(booking, dispute=bool(intent_id))
        if not summary.can_checkout:
            raise HTTPException(409, summary.checkout_blocked_reason)
        key = stripe_checkout_service.sandbox_key()
        if not settings.frontend_urls:
            raise HTTPException(503, "The checkout return address is not configured.")
        attempt = await reserve_checkout(db, summary, booking["payment_id"])
        if intent_id:
            attempt = {**attempt, "intent_id": intent_id}
            if intent["status"] == "draft":
                now, _ = await clock(db)
                await db.execute(text("""
                    UPDATE booking_dispute_intents SET status='checkout_pending', updated_at=:now,
                        payment_id=t.payment_id, checkout_transaction_id=t.id, expires_at=clock_timestamp()+INTERVAL '5 minutes'
                    FROM transactions t WHERE intent_id=:intent AND t.id=:attempt
                """), {"intent": intent_id, "attempt": attempt["id"], "now": now})
                await invalidate_booking_otp(db, booking_id, account, now, reason="dispute_checkout")
        if not attempt["stripe_checkout_session_id"] and not payment_service.checkout_price_matches(booking, summary):
            raise HTTPException(409, "The booking price changed while checkout was open.")

    # Commit the attempt before contacting Stripe. A timeout leaves the same ID available for a retry.
    try:
        session = await stripe_checkout_service.open_checkout(key, summary, attempt)
    except stripe_checkout_service.CheckoutRejected:
        async with db.begin():
            await lock_customer_booking(db, booking_id, customer_id)
            await close_checkout(db, attempt["id"], "failed")
        raise HTTPException(502, "Stripe rejected the test checkout. You can try again.") from None

    booking = await save_checkout_state(db, booking_id, customer_id, attempt["id"], session)

    if session.status == "expired" and session.payment_status == "unpaid":
        raise HTTPException(409, "The Checkout Session expired. Start checkout again.")
    if session.status == "complete" or session.payment_status != "unpaid" or booking["checkout_waiting_confirmation"]:
        raise HTTPException(409, "Checkout has finished and the payment is awaiting verification.")
    if booking["checkout_attempt_id"] != attempt["id"] or (intent_id is None and not payment_service.booking_ready_for_payment(booking)):
        raise HTTPException(409, "This booking is no longer available for checkout.")
    if booking["checkout_cancel_requested_at"] is not None:
        raise HTTPException(409, "This Checkout Session is being cancelled.")

    if not payment_service.checkout_price_matches(booking, summary):
        raise HTTPException(409, "The booking price changed while checkout was open.")

    checkout_url = session.url or ""
    parsed_url = urlparse(checkout_url)
    if parsed_url.scheme != "https" or not parsed_url.hostname:
        raise HTTPException(502, "Stripe did not return a usable checkout URL.")
    return CheckoutSession(booking_id=booking_id, checkout_session_id=session.id, checkout_url=checkout_url)


async def cancel_checkout(
    db: AsyncSession, booking_id: UUID, customer_id: UUID, session_id: str,
) -> CheckoutSummary:
    async with db.begin():
        await lock_customer_booking(db, booking_id, customer_id)
        summary = await payment_service.get_checkout_summary(db, booking_id, customer_id)
        attempt = await find_checkout_session(db, booking_id, session_id)
        if attempt["status"] in ("expired", "cancelled"):
            return summary
        if attempt["status"] != "pending" or summary.payment_status != "pending":
            raise HTTPException(409, "This payment can no longer be cancelled in Checkout.")
        if summary.checkout_waiting_confirmation:
            raise HTTPException(409, "Checkout already finished. Check the payment status.")
        key = stripe_checkout_service.sandbox_key()
        await db.execute(text("""
            UPDATE transactions SET checkout_cancel_requested_at =
                COALESCE(checkout_cancel_requested_at, clock_timestamp())
            WHERE id = :attempt_id
        """), {"attempt_id": attempt["id"]})

    session = await stripe_checkout_service.expire_checkout(key, summary, attempt)
    if session.status != "expired" or session.payment_status != "unpaid":
        if session.status == "open" and session.payment_status == "unpaid":
            raise HTTPException(503, "Stripe has not closed this Checkout Session yet. Retry cancellation.")
        if session.status == "complete":
            await save_checkout_state(db, booking_id, customer_id, attempt["id"], session)
        raise HTTPException(409, "Checkout already finished. Refresh the payment summary.")

    async with db.begin():
        await lock_customer_booking(db, booking_id, customer_id)
        await close_checkout(db, attempt["id"], "expired")
        return await payment_service.get_checkout_summary(db, booking_id, customer_id)


async def save_checkout_state(
    db: AsyncSession, booking_id: UUID, customer_id: UUID, attempt_id: UUID,
    session: stripe_checkout_service.StripeSession,
):
    async with db.begin():
        await lock_customer_booking(db, booking_id, customer_id)
        booking = await payment_service.load_checkout_booking(db, booking_id, customer_id)
        # A webhook or cancellation may have settled this attempt while the Stripe request ran.
        if booking["checkout_attempt_id"] != attempt_id:
            return booking
        await save_stripe_session(db, attempt_id, session)
        if session.status == "expired" and session.payment_status == "unpaid":
            await close_checkout(db, attempt_id, "expired")
        elif session.status == "complete":
            await db.execute(text("""
                UPDATE transactions SET last_error_code = :waiting_code,
                    last_error_message = 'Checkout finished. Stripe payment confirmation is pending.',
                    updated_at = clock_timestamp()
                WHERE id = :attempt_id AND last_error_code IS DISTINCT FROM :waiting_code
            """), {"attempt_id": attempt_id, "waiting_code": payment_service.CHECKOUT_WAITING_CONFIRMATION})
        return await payment_service.load_checkout_booking(db, booking_id, customer_id)


async def find_checkout_session(db: AsyncSession, booking_id: UUID, session_id: str):
    result = await db.execute(text("""
        SELECT transactions.id, transactions.stripe_checkout_session_id, transactions.status
        FROM transactions JOIN payments ON payments.id = transactions.payment_id
        WHERE payments.booking_id = :booking_id AND transactions.kind = 'checkout'
          AND transactions.stripe_checkout_session_id = :session_id
    """), {"booking_id": booking_id, "session_id": session_id})
    attempt = result.mappings().one_or_none()
    if attempt is None:
        raise HTTPException(404, "Checkout Session not found for this booking.")
    return attempt


async def lock_customer_booking(db: AsyncSession, booking_id: UUID, customer_id: UUID) -> None:
    # Serialize just this booking's database writes, including simultaneous checkout requests.
    found = await db.scalar(text("""
        SELECT booking_id FROM bookings
        WHERE booking_id = :booking_id AND customer_id = :customer_id
        FOR UPDATE
    """), {"booking_id": booking_id, "customer_id": customer_id})
    if found is None:
        raise HTTPException(404, "Booking not found.")


async def reserve_checkout(db: AsyncSession, summary: CheckoutSummary, payment_id: UUID | None):
    if summary.payment_status == "pending":
        result = await db.execute(text("""
            SELECT id, stripe_checkout_session_id, created_at
            FROM transactions
            WHERE payment_id = :payment_id AND kind = 'checkout' AND status = 'pending'
        """), {"payment_id": payment_id})
        attempt = result.mappings().one_or_none()
        if attempt is None:
            raise HTTPException(409, "This payment is awaiting verification.")
        if attempt["stripe_checkout_session_id"] is None and payment_service.checkout_retry_window_closed(attempt["created_at"]):
            raise HTTPException(409, payment_service.CHECKOUT_REVIEW_MESSAGE)
        return attempt

    payment_id = await save_payment_snapshot(db, summary)
    await db.execute(text("""
        INSERT INTO payment_status_history (payment_id, previous_status, new_status, source)
        VALUES (:payment_id, 'unpaid', 'pending', 'checkout')
    """), {"payment_id": payment_id})
    result = await db.execute(text("""
        INSERT INTO transactions (payment_id, kind, currency, amount_poisha)
        VALUES (:payment_id, 'checkout', :currency, :total_amount_poisha)
        RETURNING id, stripe_checkout_session_id, created_at
    """), {
        "payment_id": payment_id,
        "currency": summary.currency,
        "total_amount_poisha": summary.total_amount_poisha,
    })
    return result.mappings().one()


async def save_payment_snapshot(db: AsyncSession, summary: CheckoutSummary) -> UUID:
    result = await db.execute(text("""
        INSERT INTO payments (
            booking_id, status, currency, commission_bps, service_subtotal_poisha,
            platform_fee_poisha, tax_amount_poisha, total_amount_poisha
        ) VALUES (
            :booking_id, 'pending', :currency, :commission, :service_subtotal_poisha,
            :platform_fee_poisha, :tax_amount_poisha, :total_amount_poisha
        )
        ON CONFLICT (booking_id) DO UPDATE SET
            status = 'pending', currency = EXCLUDED.currency, commission_bps=EXCLUDED.commission_bps,
            service_subtotal_poisha = EXCLUDED.service_subtotal_poisha,
            platform_fee_poisha = EXCLUDED.platform_fee_poisha,
            tax_amount_poisha = EXCLUDED.tax_amount_poisha,
            total_amount_poisha = EXCLUDED.total_amount_poisha,
            updated_at = clock_timestamp()
        WHERE payments.status = 'unpaid'
        RETURNING id
    """), {
        "booking_id": summary.booking_id, "commission": settings.provider_commission_bps,
        "currency": summary.currency,
        "service_subtotal_poisha": summary.service_subtotal_poisha,
        "platform_fee_poisha": summary.platform_fee_poisha,
        "tax_amount_poisha": summary.tax_amount_poisha,
        "total_amount_poisha": summary.total_amount_poisha,
    })
    payment_id = result.scalar_one_or_none()
    if payment_id is None:
        raise HTTPException(409, "This booking's payment status has changed. Try again.")
    return payment_id


async def save_stripe_session(db: AsyncSession, attempt_id: UUID, session: stripe_checkout_service.StripeSession) -> None:
    saved = await db.scalar(text("""
        UPDATE transactions
        SET stripe_checkout_session_id = :session_id,
            stripe_payment_intent_id = COALESCE(CAST(:payment_intent AS text), stripe_payment_intent_id),
            updated_at = clock_timestamp()
        WHERE id = :attempt_id AND status = 'pending'
          AND (stripe_checkout_session_id IS NULL OR stripe_checkout_session_id = :session_id)
          AND (stripe_payment_intent_id IS NULL OR CAST(:payment_intent AS text) IS NULL
               OR stripe_payment_intent_id = :payment_intent)
        RETURNING id
    """), {"attempt_id": attempt_id, "session_id": session.id, "payment_intent": session.payment_intent})
    if saved is None:
        raise HTTPException(409, "This checkout attempt has changed. Refresh the payment summary.")


async def close_checkout(db: AsyncSession, attempt_id: UUID, status: str, *, event_id: str | None = None) -> None:
    # A failed create may be retried only when no Stripe session was recorded for that attempt.
    payment_id = await db.scalar(text("""
        UPDATE transactions SET status = CASE
            WHEN :status = 'expired' AND checkout_cancel_requested_at IS NOT NULL THEN 'cancelled'
            ELSE :status END, updated_at = clock_timestamp()
        WHERE id = :attempt_id AND status = 'pending'
          AND (:status <> 'failed' OR stripe_checkout_session_id IS NULL)
        RETURNING payment_id
    """), {"attempt_id": attempt_id, "status": status})
    if payment_id is None:
        return
    await db.execute(text("""
        UPDATE booking_dispute_intents i SET status=t.status,closed_at=clock_timestamp(),updated_at=clock_timestamp()
        FROM transactions t WHERE i.checkout_transaction_id=t.id AND t.id=:attempt_id
          AND i.status IN ('checkout_pending','reconciliation_required')
    """), {"attempt_id": attempt_id})
    reopened = await db.scalar(text("""
        UPDATE payments SET status = 'unpaid', updated_at = clock_timestamp()
        WHERE id = :payment_id AND status = 'pending'
        RETURNING id
    """), {"payment_id": payment_id})
    if reopened is not None:
        await db.execute(text("""
            INSERT INTO payment_status_history (payment_id, previous_status, new_status, source, stripe_event_id)
            VALUES (:payment_id, 'pending', 'unpaid', 'stripe', :event_id)
        """), {"payment_id": payment_id, "event_id": event_id})
