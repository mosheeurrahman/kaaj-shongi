"""One-time Stripe Sandbox payments for approved provider verification terms."""
import logging
from datetime import timedelta
from urllib.parse import urlparse
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services import email_service, stripe_checkout_service as stripe
from app.services.payment_service import stripe_retry_window_closed
from app.services.scheduling_service import lock_provider


logger = logging.getLogger(__name__)
SUBSCRIPTION_TERM = timedelta(days=30)


async def _load(db, provider_id, subscription_id):
    await lock_provider(db, provider_id)
    row = (await db.execute(text("""
        SELECT s.*, v.status AS verification_status, p.email
        FROM provider_subscriptions s JOIN provider_verifications v ON v.id=s.verification_id
        JOIN providers p ON p.id=s.provider_id
        WHERE s.id=:id AND s.provider_id=:provider AND v.provider_id=s.provider_id
        FOR UPDATE OF s
    """), {"id": subscription_id, "provider": provider_id})).mappings().first()
    if not row:
        raise HTTPException(404, "Subscription payment not found.")
    return row


def _summary(row):
    return stripe.SubscriptionCheckout(
        provider_id=row["provider_id"], subscription_id=row["id"],
        total_amount_poisha=row["amount_poisha"], currency=row["currency"],
    )


async def _record(db, row, status, *, session=None, event_id=None, error=None, paid_at=None, start=None):
    intent = session.payment_intent if session else None
    if session and row["stripe_checkout_session_id"] not in (None, session.id):
        raise HTTPException(409, "Checkout session does not match the subscription.")
    if intent and row["stripe_payment_intent_id"] not in (None, intent):
        raise HTTPException(409, "Payment reference does not match the subscription.")
    until = start + SUBSCRIPTION_TERM if start else None
    await db.execute(text("""
        UPDATE provider_subscriptions SET status=:status, last_error=:error,
          stripe_checkout_session_id=COALESCE(:session,stripe_checkout_session_id),
          stripe_payment_intent_id=COALESCE(:intent,stripe_payment_intent_id),
          stripe_event_id=COALESCE(:event,stripe_event_id), paid_at=:paid_at,
          valid_from=:start,valid_until=:until,updated_at=clock_timestamp(),
          history=history || jsonb_build_array(jsonb_build_object(
              'status',CAST(:status AS text),'at',clock_timestamp(),
              'stripe_event_id',CAST(:event AS text),'error',CAST(:error AS text)))
        WHERE id=:id
    """), {"id": row["id"], "status": status, "error": error, "event": event_id,
           "session": session.id if session else None, "intent": intent,
           "paid_at": paid_at, "start": start, "until": until})
    return until


async def _reserve(db, provider_id):
    await lock_provider(db, provider_id)
    verification_id = await db.scalar(text("""
        SELECT id FROM provider_verifications WHERE provider_id=:provider AND status='approved'
    """), {"provider": provider_id})
    if not verification_id:
        raise HTTPException(409, "Verification approval is required before checkout.")
    row = (await db.execute(text("""
        SELECT * FROM provider_subscriptions
        WHERE provider_id=:provider AND (status='pending' OR (verification_id=:verification AND status='review'))
        ORDER BY status DESC LIMIT 1
    """), {"provider": provider_id, "verification": verification_id})).mappings().first()
    if row:
        if row["status"] == "review" or row["verification_id"] != verification_id:
            raise HTTPException(409, "Resolve the previous subscription payment before starting another.")
        return row
    return (await db.execute(text("""
        INSERT INTO provider_subscriptions(provider_id,verification_id,history)
        VALUES (:provider,:verification,jsonb_build_array(jsonb_build_object('status','pending','at',clock_timestamp())))
        RETURNING *
    """), {"provider": provider_id, "verification": verification_id})).mappings().one()


async def start_checkout(db: AsyncSession, provider_id: UUID):
    stripe.sandbox_key()
    if not settings.frontend_urls:
        raise HTTPException(503, "Checkout return address is not configured.")
    async with db.begin():
        row = await _reserve(db, provider_id)
    status, url = await _sync(db, row)
    if status != "pending" or not url:
        raise HTTPException(409, "Checkout is no longer open. Refresh subscription status.")
    checkout = urlparse(url)
    if checkout.scheme != "https" or checkout.netloc != "checkout.stripe.com":
        raise HTTPException(502, "Stripe returned an unexpected checkout URL.")
    return {"id": row["id"], "checkout_url": url}


async def _sync(db, row, *, cancel=False):
    # Persist the reservation before contacting Stripe. Unknown outcomes reuse its idempotency key.
    key = stripe.sandbox_key()
    summary = _summary(row)
    if not row["stripe_checkout_session_id"] and stripe_retry_window_closed(row["created_at"]):
        async with db.begin():
            current = await _load(db, row["provider_id"], row["id"])
            if current["status"] == "pending" and not current["stripe_checkout_session_id"]:
                await _record(db, current, "review", error="Unknown checkout creation. Reconcile with Stripe.")
                return "review", None
            return current["status"], None
    try:
        if cancel and row["stripe_checkout_session_id"]:
            session = await stripe.expire_checkout(key, summary, row)
        else:
            session = await stripe.open_checkout(key, summary, row)
            if cancel and session.status == "open":
                session = await stripe.expire_checkout(key, summary, {**row, "stripe_checkout_session_id": session.id})
    except stripe.CheckoutRejected:
        async with db.begin():
            current = await _load(db, row["provider_id"], row["id"])
            if current["status"] == "pending" and not current["stripe_checkout_session_id"]:
                await _record(db, current, "failed", error="Stripe rejected checkout creation.")
        raise HTTPException(502, "Stripe rejected checkout. Please try again.") from None

    async with db.begin():
        current = await _load(db, row["provider_id"], row["id"])
        if current["status"] != "pending":
            return current["status"], None
        if current["stripe_checkout_session_id"] not in (None, session.id):
            raise HTTPException(409, "Checkout session does not match the subscription.")
        if session.status == "expired" and session.payment_status == "unpaid":
            status = "cancelled" if cancel else "expired"
            await _record(db, current, status, session=session)
            return status, None
        # A later Stripe lookup can expose the payment intent for the first time.
        # Bind it before recovery so a conflicting event cannot activate this term.
        if session.payment_intent and current["stripe_payment_intent_id"] not in (None, session.payment_intent):
            raise HTTPException(409, "Conflicting subscription payment reference.")
        if not current["stripe_checkout_session_id"] or (
            session.payment_intent and not current["stripe_payment_intent_id"]
        ):
            await _record(db, current, "pending", session=session, error=current["last_error"])
        approved = current["verification_status"] == "approved"
    if session.status == "complete" and session.payment_status == "paid":
        from app.services.stripe_webhook_service import process_webhook
        event = await stripe.find_checkout_completion_event(key, session)
        if event:
            stripe.verify_checkout_session(event["data"]["object"], summary, current)
            await process_webhook(db, event)
            async with db.begin():
                current = await _load(db, row["provider_id"], row["id"])
                return current["status"], None
    if approved and session.status == "open" and session.payment_status == "unpaid":
        return "pending", session.url
    return "pending", None


async def _manage(db, provider_id, subscription_id, *, cancel):
    async with db.begin():
        row = await _load(db, provider_id, subscription_id)
        if row["status"] != "pending":
            return {"status": row["status"]}
        if row["verification_status"] != "approved" and not row["stripe_checkout_session_id"]:
            await _record(db, row, "review", error="Verification revoked while checkout creation was uncertain.")
            return {"status": "review"}
    status, _ = await _sync(db, row, cancel=cancel)
    return {"status": status}


async def check_checkout(db: AsyncSession, provider_id: UUID, subscription_id: UUID):
    return await _manage(db, provider_id, subscription_id, cancel=False)


async def cancel_checkout(db: AsyncSession, provider_id: UUID, subscription_id: UUID):
    return await _manage(db, provider_id, subscription_id, cancel=True)


async def apply_event(db, event, payload):
    """Called inside the Stripe receipt transaction. Return mail parameters for post-commit delivery."""
    metadata = payload["metadata"]
    try:
        provider_id = UUID(metadata["provider_id"])
        subscription_id = UUID(metadata["subscription_id"])
    except (KeyError, ValueError, TypeError, AttributeError):
        raise HTTPException(400, "Invalid subscription reference.") from None
    row = await _load(db, provider_id, subscription_id)
    summary = _summary(row)
    event_id = event["id"]
    if event["type"] == "payment_intent.payment_failed":
        # A declined card can be retried inside the open session.
        intent = payload.get("id")
        if (metadata != summary.metadata or payload.get("currency") != summary.currency
                or payload.get("amount") != summary.total_amount_poisha
                or not isinstance(intent, str) or not intent.startswith("pi_")
                or row["stripe_payment_intent_id"] not in (None, intent)):
            raise HTTPException(409, "Stripe card failure does not match subscription.")
        if row["status"] == "pending":
            await _record(db, row, "pending", event_id=event_id, error="Card declined. Retry or cancel checkout.")
        return None

    session = stripe.verify_checkout_session(payload, summary, row)
    if event["type"] == "checkout.session.expired":
        if row["status"] == "pending" and session.status == "expired" and session.payment_status == "unpaid":
            await _record(db, row, "expired", session=session, event_id=event_id)
        return None
    if session.status != "complete" or session.payment_status != "paid":
        return None
    if not session.payment_intent or not session.payment_intent.startswith("pi_"):
        raise HTTPException(409, "Subscription payment reference is missing.")
    if row["stripe_payment_intent_id"] not in (None, session.payment_intent):
        raise HTTPException(409, "Conflicting subscription payment reference.")
    if row["paid_at"] is not None:
        return None
    now = await db.scalar(text("SELECT clock_timestamp()"))
    if row["verification_status"] != "approved" or row["status"] != "pending":
        await _record(db, row, "review", session=session, event_id=event_id, paid_at=now,
                      error="Payment confirmed after verification or checkout closed. Review with Stripe.")
        return None
    end = await db.scalar(text("""
        SELECT max(valid_until) FROM provider_subscriptions
        WHERE provider_id=:provider AND verification_id=:verification AND status='paid'
    """), {"provider": provider_id, "verification": row["verification_id"]})
    start = max(now, end) if end else now
    until = await _record(db, row, "paid", session=session, event_id=event_id, paid_at=now, start=start)
    return row["email"], start, until


async def notify_paid(email, start, until):
    try:
        await email_service.send_email(
            recipient_email=email, subject="KaajShongi subscription payment confirmed",
            text_content=f"Your BDT 200 Sandbox payment was confirmed. Your 30-day term runs from "
                         f"{start.isoformat()} until {until.isoformat()}. Renewal is manual.",
        )
    except Exception as exc:
        logger.warning("Subscription payment notification failed (%s)", type(exc).__name__)
