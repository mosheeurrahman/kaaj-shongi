import argparse
import asyncio
import logging

from sqlalchemy import text

from app.database import AsyncSessionLocal, database_unavailable, engine
from app.services import email_service
from app.services.invoice_email_service import process_next_email
from app.services.invoice_pdf_service import process_next_pdf


logger = logging.getLogger(__name__)


async def process_notification(db):
    if not email_service.email_is_configured():
        return False
    async with db.begin():
        await db.execute(text("""
            UPDATE dispute_notifications SET status='uncertain'
            WHERE status='sending' AND due_at<=clock_timestamp()
        """))
        row = (await db.execute(text("""
            SELECT n.*, d.booking_id, CASE n.recipient WHEN 'provider' THEN p.email ELSE c.email END AS email
            FROM dispute_notifications n JOIN booking_disputes d USING(dispute_id)
            JOIN customers c ON c.id=d.customer_id JOIN providers p ON p.id=d.provider_id
            WHERE n.status='queued' AND n.due_at<=clock_timestamp()
            ORDER BY n.due_at LIMIT 1 FOR UPDATE OF n SKIP LOCKED
        """))).mappings().first()
        if not row:
            return False
        key = {k: row[k] for k in ("dispute_id", "event", "recipient")}
        await db.execute(text("""
            UPDATE dispute_notifications SET status='sending',attempts=attempts+1,
                due_at=clock_timestamp()+INTERVAL '2 minutes'
            WHERE dispute_id=:dispute_id AND event=:event AND recipient=:recipient
        """), key)
    message = {
        "submitted": "A complaint has been submitted. Respond within 48 hours of submission.",
        "responded": "The provider submitted a response for administrative review.",
        "settled": "Your dispute has been settled. Open the booking to view the decision.",
    }[row["event"]]
    result = await email_service.send_email(
        recipient_email=row["email"], subject="KaajShongi dispute update",
        text_content=f"{message} Booking reference: {row['booking_id']}",
    )
    retry = result.outcome == "failed" and result.reason == "rate_limited" and row["attempts"] < 2
    async with db.begin():
        await db.execute(text("""
            UPDATE dispute_notifications SET status=:status,due_at=clock_timestamp()+make_interval(secs => :delay)
            WHERE dispute_id=:dispute_id AND event=:event AND recipient=:recipient AND status='sending'
        """), {**key, "status": "queued" if retry else result.outcome, "delay": max(60,result.retry_after_seconds or 0)})
    return True


async def recover_checkout(db):
    from app.services import checkout_service, stripe_webhook_service

    async with db.begin():
        await db.execute(text("""
            UPDATE booking_dispute_intents SET status='expired',closed_at=clock_timestamp(),updated_at=clock_timestamp()
            WHERE status='draft' AND expires_at<=clock_timestamp()
        """))
        row = (await db.execute(text("""
            WITH next_intent AS (
                SELECT i.intent_id,t.stripe_checkout_session_id,t.created_at
                FROM booking_dispute_intents i JOIN transactions t ON t.id=i.checkout_transaction_id
                WHERE i.status='checkout_pending' AND i.expires_at<=clock_timestamp()
                ORDER BY i.expires_at LIMIT 1 FOR UPDATE OF i SKIP LOCKED
            )
            UPDATE booking_dispute_intents i SET expires_at=clock_timestamp()+INTERVAL '5 minutes',
                status=CASE WHEN n.stripe_checkout_session_id IS NULL
                    AND n.created_at<=clock_timestamp()-INTERVAL '23 hours 59 minutes'
                    THEN 'reconciliation_required' ELSE i.status END, updated_at=clock_timestamp()
            FROM next_intent n WHERE i.intent_id=n.intent_id RETURNING i.*,n.stripe_checkout_session_id
        """))).mappings().first()
    if not row:
        return False
    if row["stripe_checkout_session_id"]:
        await stripe_webhook_service.check_checkout_status(db, row["booking_id"], row["customer_id"])
    elif row["status"] == "checkout_pending":
        await checkout_service.start_checkout(db, row["booking_id"], row["customer_id"], intent_id=row["intent_id"])
    else:
        logger.error("Dispute checkout requires reconciliation for intent %s", row["intent_id"])
    return True


async def due_queues(db):
    # One read on idle ticks. These are hints only. Claims still check eligibility
    # and lock rows in their own transactions, including after a worker restart.
    row = (await db.execute(text("""
        SELECT EXISTS (
            SELECT FROM invoices WHERE
                (pdf_status IN ('pending','failed') AND pdf_attempts < 5 AND pdf_next_attempt_at <= now())
                OR (pdf_status='rendering' AND pdf_claimed_at <= now() - interval '2 minutes')
        ) AS pdf, EXISTS (
            SELECT FROM invoice_email_attempts WHERE
                (status='queued' AND send_after <= now() AND :mail)
                OR (status='sending' AND started_at <= now() - interval '2 minutes')
        ) AS email, :mail AND EXISTS (
            SELECT FROM dispute_notifications WHERE status IN ('queued','sending') AND due_at <= now()
        ) AS notification, EXISTS (
            SELECT FROM booking_dispute_intents WHERE status IN ('draft','checkout_pending') AND expires_at <= now()
        ) AS checkout
    """), {"mail": email_service.email_is_configured()})).mappings().one()
    return row


async def _process_queues(once: bool, stop: asyncio.Event) -> bool:
    try:
        async with AsyncSessionLocal() as db:
            # Only the idle probe is a standalone read. Queue claims use fresh transactions.
            await db.connection(execution_options={"isolation_level": "AUTOCOMMIT"})
            due = await due_queues(db)
    except Exception as exc:
        if once or database_unavailable(exc):
            raise
        # Keep independent queues available if the combined check fails.
        logger.warning("Queue check failed (%s)", type(exc).__name__)
        due = dict(pdf=True, email=True, notification=True, checkout=True)

    busy = False
    for process, ready in (
        (process_next_pdf, due["pdf"]),
        (process_next_email, due["email"] or due["pdf"]),
        (process_notification, due["notification"]),
        (recover_checkout, due["checkout"]),
    ):
        if stop.is_set():
            break
        if not ready:
            continue
        try:
            async with AsyncSessionLocal() as db:
                busy |= await process(db)
        except Exception as exc:
            if once or database_unavailable(exc):
                raise
            logger.warning("Queue %s failed (%s)", process.__name__, type(exc).__name__)
    return busy


async def run_worker(once: bool, stop: asyncio.Event | None = None, wake: asyncio.Event | None = None) -> None:
    stop = stop or asyncio.Event()
    retry_delay = 10
    try:
        while not stop.is_set():
            if wake:
                wake.clear()
            try:
                busy = await _process_queues(once, stop)
            except Exception as exc:
                if once or not database_unavailable(exc):
                    raise
                logger.warning("Database unavailable (%s). Retrying queues in %ds",
                               type(exc.__cause__ or exc).__name__, retry_delay)
                # Queue wake-ups must not bypass the outage delay.
                try:
                    await asyncio.wait_for(stop.wait(), timeout=retry_delay)
                except asyncio.TimeoutError:
                    retry_delay = min(retry_delay * 2, 120)
                continue
            retry_delay = 10
            if once:
                return
            if not busy:
                try:
                    await asyncio.wait_for((wake or stop).wait(), timeout=5)
                except asyncio.TimeoutError:
                    pass
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate and email saved invoice PDFs.")
    parser.add_argument("--once", action="store_true", help="Process at most one PDF and one email, then exit.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(run_worker(args.once))
    except KeyboardInterrupt:
        pass
