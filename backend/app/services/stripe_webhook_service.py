from uuid import UUID

import stripe
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services import checkout_service, payment_service, refund_processing_service, refund_service, stripe_checkout_service
from app.services import subscription_service
from app.services.invoice_service import create_paid_booking_invoice
from app.services.provider_earnings_service import record_earning
from app.services.stripe_checkout_service import StripeSession
from app.services.stripe_refund_service import REFUND_EVENTS


CHECKOUT_EVENTS = {"checkout.session.completed", "checkout.session.expired", "payment_intent.payment_failed"}


def verify_event(payload: bytes, signature: str | None) -> dict:
    secret = settings.stripe_webhook_secret.get_secret_value().strip()
    if not secret.startswith("whsec_"):
        raise HTTPException(503, "Stripe webhook signing is not configured.")
    try:
        event = stripe.Webhook.construct_event(payload, signature, secret).to_dict()
    except (stripe.SignatureVerificationError, ValueError, TypeError, AttributeError):
        raise HTTPException(400, "Invalid Stripe webhook signature or payload.") from None
    validate_sandbox_event(event)
    return event


def validate_sandbox_event(event: dict) -> None:
    if event.get("livemode") is not False:
        raise HTTPException(400, "Only Stripe Sandbox events are accepted.")
    if not isinstance(event.get("id"), str) or not event["id"].startswith("evt_"):
        raise HTTPException(400, "Invalid Stripe event ID.")


async def check_checkout_status(db: AsyncSession, booking_id: UUID, customer_id: UUID):
    async with db.begin():
        booking = await payment_service.load_checkout_booking(db, booking_id, customer_id)
        summary = payment_service.build_checkout_summary(booking)
        if summary.payment_status != "pending" or not summary.checkout_session_id:
            return summary
        attempt = {"id": booking["checkout_attempt_id"], "stripe_checkout_session_id": summary.checkout_session_id}

    key = stripe_checkout_service.sandbox_key()
    session = await stripe_checkout_service.open_checkout(key, summary, attempt)
    booking = await checkout_service.save_checkout_state(db, booking_id, customer_id, attempt["id"], session)
    if booking["checkout_attempt_id"] != attempt["id"]:
        return payment_service.build_checkout_summary(booking)
    if session.status == "complete" and session.payment_status == "paid":
        event = await stripe_checkout_service.find_checkout_completion_event(key, session)
        if event is not None:
            validate_sandbox_event(event)
            await process_webhook(db, event)
    return await payment_service.get_checkout_summary(db, booking_id, customer_id)


async def claim_event(db, event):
    # The receipt and the payment updates commit together so a failed delivery can be retried.
    return await db.scalar(text("""
        INSERT INTO stripe_webhook_events (stripe_event_id, event_type)
        VALUES (:event_id, :event_type)
        ON CONFLICT (stripe_event_id) DO NOTHING
        RETURNING stripe_event_id
    """), {"event_id": event["id"], "event_type": event["type"]})


async def _process_subscription_event(db, event, payment_object):
    """Apply the payment once and notify the provider only after the transaction commits."""
    validate_sandbox_event(event)
    async with db.begin():
        if not await claim_event(db, event):
            return {"status": "duplicate"}
        notification = await subscription_service.apply_event(db, event, payment_object)
    if notification:
        await subscription_service.notify_paid(*notification)
    return {"status": "processed"}


async def process_webhook(db: AsyncSession, event: dict) -> dict[str, str]:
    event_type = event.get("type")
    if not isinstance(event_type, str) or event_type not in CHECKOUT_EVENTS | REFUND_EVENTS:
        return {"status": "ignored"}

    data = event.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("object"), dict):
        raise HTTPException(400, "Stripe webhook is missing its payment details.")
    payment_object = data["object"]
    metadata = payment_object.get("metadata")
    if not isinstance(metadata, dict):
        return {"status": "ignored"}
    if event_type in CHECKOUT_EVENTS and metadata.get("checkout_purpose") == stripe_checkout_service.SUBSCRIPTION_PURPOSE:
        return await _process_subscription_event(db, event, payment_object)
    if "booking_id" not in metadata or "transaction_id" not in metadata:
        return {"status": "ignored"}

    try:
        booking_id = UUID(metadata["booking_id"])
        attempt_id = UUID(metadata["transaction_id"])
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, "Invalid booking or payment attempt reference.") from None

    async with db.begin():
        if not await claim_event(db, event):
            return {"status": "duplicate"}

        if event_type in REFUND_EVENTS:
            found = await refund_processing_service.process_refund_event(db, booking_id, attempt_id, event, payment_object)
            if not found:
                return {"status": "ignored"}
            return {"status": "processed"}

        attempt = await load_locked_attempt(db, booking_id, attempt_id)
        if attempt is None:
            return {"status": "ignored"}

        if event_type == "payment_intent.payment_failed":
            await record_card_failure(db, attempt, payment_object, event["id"])
        else:
            await process_checkout_event(db, event, attempt, payment_object)
    return {"status": "processed"}


async def load_locked_attempt(db: AsyncSession, booking_id: UUID, attempt_id: UUID):
    params = {"booking_id": booking_id, "attempt_id": attempt_id}
    # Use the same booking lock as checkout and scheduling before reading the latest payment state.
    customer_id = await db.scalar(text("""
        SELECT bookings.customer_id FROM bookings
        JOIN payments ON payments.booking_id = bookings.booking_id
        JOIN transactions ON transactions.payment_id = payments.id
        WHERE bookings.booking_id = :booking_id AND transactions.id = :attempt_id
          AND transactions.kind = 'checkout'
        FOR UPDATE OF bookings
    """), params)
    if customer_id is None:
        return None
    result = await db.execute(text("""
        SELECT transactions.id, transactions.payment_id, transactions.currency, transactions.amount_poisha,
               transactions.stripe_checkout_session_id, transactions.stripe_payment_intent_id,
               transactions.status, payments.status AS payment_status
        FROM transactions JOIN payments ON payments.id = transactions.payment_id
        WHERE transactions.id = :attempt_id AND payments.booking_id = :booking_id
    """), params)
    attempt = dict(result.mappings().one())
    attempt["booking_id"] = booking_id
    attempt["customer_id"] = customer_id
    return attempt


def verify_attempt_amount(attempt, currency: str, amount: int) -> None:
    if currency != attempt["currency"] or amount != attempt["amount_poisha"]:
        raise HTTPException(409, "Stripe payment amount or currency does not match the saved attempt.")


async def process_checkout_event(db, event, attempt, payment_object) -> None:
    try:
        session = StripeSession.model_validate(payment_object)
    except ValidationError:
        raise HTTPException(400, "Invalid Stripe Checkout Session in webhook.") from None
    verify_attempt_amount(attempt, session.currency, session.amount_total)
    if (
        not session.id.startswith("cs_test_") or session.client_reference_id != str(attempt["id"])
        or attempt["stripe_checkout_session_id"] not in (None, session.id)
        or (session.payment_intent and attempt["stripe_payment_intent_id"] not in (None, session.payment_intent))
    ):
        raise HTTPException(409, "Stripe Checkout Session does not match the saved attempt.")
    if attempt["status"] != "pending" or attempt["payment_status"] != "pending":
        if session.payment_status == "paid" and attempt["status"] != "succeeded":
            raise HTTPException(409, "Payment for closed checkout requires reconciliation.")
        return

    if event["type"] == "checkout.session.expired" and session.status == "expired" and session.payment_status == "unpaid":
        await checkout_service.save_stripe_session(db, attempt["id"], session)
        await checkout_service.close_checkout(db, attempt["id"], "expired", event_id=event["id"])
    elif event["type"] == "checkout.session.completed" and session.status == "complete" and session.payment_status == "paid":
        if not session.payment_intent or not session.payment_intent.startswith("pi_"):
            raise HTTPException(400, "Stripe Checkout payment is missing its PaymentIntent reference.")
        await checkout_service.save_stripe_session(db, attempt["id"], session)
        await mark_payment_paid(db, attempt, event)


async def record_card_failure(db, attempt, payment_object, event_id) -> None:
    payment_intent = payment_object.get("id")
    if not isinstance(payment_intent, str) or not payment_intent.startswith("pi_"):
        raise HTTPException(400, "Stripe webhook is missing its PaymentIntent reference.")
    if attempt["stripe_payment_intent_id"] not in (None, payment_intent):
        raise HTTPException(409, "Stripe PaymentIntent does not match the saved attempt.")
    verify_attempt_amount(attempt, payment_object.get("currency"), payment_object.get("amount"))
    await db.execute(text("""
        UPDATE stripe_webhook_events SET checkout_attempt_id = :attempt_id WHERE stripe_event_id = :event_id
    """), {"attempt_id": attempt["id"], "event_id": event_id})
    if attempt["status"] != "pending" or attempt["payment_status"] != "pending":
        return

    error = payment_object.get("last_payment_error")
    code = "card_payment_failed"
    if isinstance(error, dict) and isinstance(error.get("code"), str):
        code = error["code"]
    # A declined card can be retried inside the same open Stripe Checkout Session.
    await db.execute(text("""
        UPDATE transactions SET stripe_payment_intent_id = :payment_intent, last_error_code = :code,
            last_error_message = 'Stripe could not authorize the test card.', updated_at = clock_timestamp()
        WHERE id = :attempt_id AND last_error_code IS DISTINCT FROM :waiting_code
    """), {
        "attempt_id": attempt["id"], "payment_intent": payment_intent, "code": code,
        "waiting_code": payment_service.CHECKOUT_WAITING_CONFIRMATION,
    })


async def mark_payment_paid(db, attempt, event) -> None:
    booking = await payment_service.load_checkout_booking(db, attempt["booking_id"], attempt["customer_id"])
    snapshot = payment_service.build_checkout_summary(booking)
    review_code = None
    review_reason = None
    intent = booking.get("dispute_intent_id")
    metadata = event["data"]["object"]["metadata"]
    if intent:
        if (metadata.get("checkout_purpose") != "dispute" or metadata.get("dispute_intent_id") != str(intent)
                or booking["booking_status"] != "awaiting_otp" or booking["completion_verified_at"]
                or booking["checkout_attempt_id"] != attempt["id"]):
            raise HTTPException(409, "Dispute checkout requires reconciliation.")
    elif "checkout_purpose" in metadata or "dispute_intent_id" in metadata:
        raise HTTPException(409, "Checkout purpose does not match this booking payment.")
    elif not payment_follows_completion(booking, event.get("created")):
        # An old Checkout link can still send a real Sandbox payment event.
        review_code = "payment_before_otp"
        review_reason = "Review this payment. Stripe payment could not be confirmed as occurring after OTP verification."
    elif not payment_service.checkout_price_matches(booking, snapshot):
        review_code = "booking_changed_after_checkout"
        review_reason = "The booking price changed while Checkout was open. Review this payment."
    await db.execute(text("""
        UPDATE transactions SET status = 'succeeded', last_error_code = :review_code,
            last_error_message = :review_reason, updated_at = clock_timestamp()
        WHERE id = :attempt_id
    """), {"attempt_id": attempt["id"], "review_code": review_code, "review_reason": review_reason})
    await db.execute(text("""
        UPDATE payments SET status = 'paid', updated_at = clock_timestamp() WHERE id = :payment_id
    """), {"payment_id": attempt["payment_id"]})
    await db.execute(text("""
        INSERT INTO payment_status_history (payment_id, previous_status, new_status, source, stripe_event_id)
        VALUES (:payment_id, 'pending', 'paid', 'stripe', :event_id)
    """), {"payment_id": attempt["payment_id"], "event_id": event["id"]})
    if intent:
        submitted = await db.scalar(text("""
            WITH saved AS (
                UPDATE booking_dispute_intents SET status='submitted',submitted_at=clock_timestamp(),
                    updated_at=clock_timestamp()
                WHERE intent_id=:intent AND checkout_transaction_id=:attempt AND status IN ('checkout_pending','reconciliation_required')
                RETURNING *
            ), official AS (
                INSERT INTO booking_disputes(dispute_id,intent_id,payment_id,booking_id,customer_id,provider_id,
                    description,attachment_paths,status,created_at,updated_at,history)
                SELECT intent_id,intent_id,payment_id,booking_id,customer_id,provider_id,description,
                    array_remove(ARRAY[attachment_path],NULL),'awaiting_provider_response',submitted_at,submitted_at,
                    jsonb_build_array(jsonb_build_object('event','submitted','at',submitted_at,'actor_role','customer',
                        'actor_id',customer_id,'status','awaiting_provider_response'))
                FROM saved RETURNING dispute_id
            )
            INSERT INTO dispute_notifications(dispute_id,event,recipient)
            SELECT dispute_id,'submitted','provider' FROM official RETURNING dispute_id
        """), {"intent": intent, "attempt": attempt["id"]})
        if not submitted:
            raise HTTPException(409, "Complaint could not be submitted.")
        return
    if review_code is None:
        await record_earning(db, attempt["payment_id"])
        await create_paid_booking_invoice(db, attempt["payment_id"], attempt["id"], event["id"])
    await refund_service.queue_dispute_refund(db, attempt["booking_id"])


def payment_follows_completion(booking, stripe_event_time) -> bool:
    if not payment_service.booking_ready_for_payment(booking) or not isinstance(stripe_event_time, int):
        return False
    # Stripe records whole seconds, so compare both timestamps at that precision.
    otp_verified_second = int(booking["completion_verified_at"].timestamp())
    return stripe_event_time >= otp_verified_second
