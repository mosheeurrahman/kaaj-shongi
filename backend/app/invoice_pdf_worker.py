import argparse
import asyncio
import logging

from sqlalchemy import text

from app.database import AsyncSessionLocal, database_unavailable, engine
from app.services import email_service
from app.services.invoice_email_service import process_next_email
from app.services.invoice_pdf_service import process_next_pdf
from app.workers.dispute_jobs import process_notification, recover_checkout


logger = logging.getLogger(__name__)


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
