from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import email_service
from app.services.email_service import EmailDeliveryResult


async def queue_ready_invoices(db: AsyncSession, invoice_id: UUID) -> None:
    await db.execute(text("""
            INSERT INTO invoice_email_attempts (invoice_id, recipient_email, kind)
            SELECT invoices.id, customers.email, 'automatic'
            FROM invoices
            JOIN bookings ON bookings.booking_id = invoices.booking_id
            JOIN customers ON customers.id = bookings.customer_id
            WHERE invoices.pdf_status = 'ready'
              AND invoices.id = :invoice_id
              AND NOT EXISTS (
                  SELECT 1 FROM invoice_email_attempts WHERE invoice_id = invoices.id
              )
            FOR UPDATE OF invoices SKIP LOCKED
            ON CONFLICT DO NOTHING
    """), {"invoice_id": invoice_id})


async def queue_invoice_resend(db: AsyncSession, customer_id: UUID, invoice_id: UUID) -> UUID:
    async with db.begin():
        result = await db.execute(text("""
            SELECT invoices.pdf_status, customers.email
            FROM invoices
            JOIN bookings ON bookings.booking_id = invoices.booking_id
            JOIN customers ON customers.id = bookings.customer_id
            WHERE invoices.id = :invoice_id AND customers.id = :customer_id
            FOR UPDATE OF invoices
        """), {"customer_id": customer_id, "invoice_id": invoice_id})
        invoice = result.mappings().one_or_none()
        if invoice is None:
            raise HTTPException(404, "Invoice not found.")
        if invoice["pdf_status"] != "ready":
            raise HTTPException(409, "The invoice PDF is still being prepared.")

        result = await db.execute(text("""
            SELECT status,
                   CAST(ceil(EXTRACT(EPOCH FROM created_at + INTERVAL '1 minute' - clock_timestamp())) AS integer)
                       AS retry_after
            FROM invoice_email_attempts
            WHERE invoice_id = :invoice_id
            ORDER BY (status IN ('queued', 'sending')) DESC, created_at DESC, id DESC LIMIT 1
        """), {"invoice_id": invoice_id})
        last_attempt = result.mappings().one_or_none()
        if last_attempt is not None:
            if last_attempt["status"] in ("queued", "sending"):
                raise HTTPException(409, "An invoice email is already queued or sending.")
            if last_attempt["retry_after"] > 0:
                raise HTTPException(
                    429, "Please wait before requesting another invoice email.",
                    headers={"Retry-After": str(last_attempt["retry_after"])},
                )

        return await db.scalar(text("""
            INSERT INTO invoice_email_attempts (invoice_id, recipient_email, kind)
            VALUES (:invoice_id, :email, 'resend')
            RETURNING id
        """), {"invoice_id": invoice_id, "email": invoice["email"]})


async def claim_invoice_email(db: AsyncSession) -> dict | None:
    async with db.begin():
        result = await db.execute(text("""
            WITH next_email AS (
                SELECT attempts.id, invoices.invoice_number, invoices.pdf_content, invoices.refund_amount_poisha, customers.email
                FROM invoice_email_attempts AS attempts
                JOIN invoices ON invoices.id = attempts.invoice_id AND invoices.pdf_status = 'ready'
                JOIN bookings ON bookings.booking_id = invoices.booking_id
                JOIN customers ON customers.id = bookings.customer_id
                WHERE attempts.status = 'queued' AND attempts.send_after <= clock_timestamp()
                ORDER BY attempts.send_after, attempts.id
                LIMIT 1
                FOR UPDATE OF attempts SKIP LOCKED
            )
            UPDATE invoice_email_attempts AS attempts
            SET status = 'sending', started_at = clock_timestamp(), recipient_email = next_email.email
            FROM next_email
            WHERE attempts.id = next_email.id
            RETURNING attempts.id, attempts.invoice_id, attempts.recipient_email,
                      next_email.invoice_number, next_email.pdf_content, next_email.refund_amount_poisha
        """))
        attempt = result.mappings().one_or_none()
        if attempt is None:
            return None
        return dict(attempt)


async def queue_email_retry(db: AsyncSession, attempt: dict, result: EmailDeliveryResult) -> None:
    # Count retries since the latest automatic send or explicit resend.
    retry_count = await db.scalar(text("""
        SELECT count(*)
        FROM invoice_email_attempts AS retries
        WHERE retries.invoice_id = :invoice_id AND retries.kind = 'retry'
          AND retries.created_at >= (
              SELECT max(created_at)
              FROM invoice_email_attempts
              WHERE invoice_id = :invoice_id AND kind IN ('automatic', 'resend')
          )
    """), {"invoice_id": attempt["invoice_id"]})
    if retry_count >= 2:
        return
    delay = max(60 * (retry_count + 1), result.retry_after_seconds or 0)
    await db.execute(text("""
        INSERT INTO invoice_email_attempts (invoice_id, recipient_email, kind, send_after)
        VALUES (:invoice_id, :email, 'retry', clock_timestamp() + make_interval(secs => :delay))
    """), {"invoice_id": attempt["invoice_id"], "email": attempt["recipient_email"], "delay": delay})


async def save_email_result(db: AsyncSession, attempt: dict, result: EmailDeliveryResult) -> None:
    async with db.begin():
        # Serialize a scheduled retry with any customer resend for the same invoice.
        await db.scalar(text("SELECT id FROM invoices WHERE id = :invoice_id FOR UPDATE"), {
            "invoice_id": attempt["invoice_id"],
        })
        saved = await db.scalar(text("""
            UPDATE invoice_email_attempts
            SET status = :status, provider_message_id = :message_id, reason = :reason, finished_at = clock_timestamp()
            WHERE id = :id AND status = 'sending'
            RETURNING id
        """), {
            "id": attempt["id"], "status": result.outcome, "message_id": result.message_id,
            "reason": result.reason,
        })
        if saved is not None and result.outcome == "failed" and result.reason == "rate_limited":
            await queue_email_retry(db, attempt, result)


async def resolve_expired_sends(db: AsyncSession) -> None:
    async with db.begin():
        # A worker may have stopped after Brevo received the message.
        await db.execute(text("""
            UPDATE invoice_email_attempts
            SET status = 'uncertain', reason = 'send_interrupted', finished_at = clock_timestamp()
            WHERE status = 'sending' AND started_at <= clock_timestamp() - INTERVAL '2 minutes'
        """))


async def process_next_email(db: AsyncSession) -> bool:
    await resolve_expired_sends(db)
    if not email_service.email_is_configured():
        return False

    attempt = await claim_invoice_email(db)
    if attempt is None:
        return False
    amount = attempt["refund_amount_poisha"]
    refund = f"\nConfirmed refund: BDT {amount // 100}.{amount % 100:02d}." if amount else ""
    number = attempt["invoice_number"]
    result = await email_service.send_email(
        recipient_email=attempt["recipient_email"], subject=f"Your KaajShongi invoice {number}",
        text_content=f"Your invoice is attached.{refund}\nStripe Sandbox test transaction. No real money transferred.",
        pdf_attachment=(f"{number}.pdf", attempt["pdf_content"]),
    )
    await save_email_result(db, attempt, result)
    return True
