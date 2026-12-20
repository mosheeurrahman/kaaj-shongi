import asyncio
import json
import subprocess
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.booking_schedule import SLOTS
from app.services.invoice_email_service import queue_ready_invoices


RENDERER = Path(__file__).resolve().parents[2] / "invoice_pdf" / "render_invoice.cjs"
AMOUNT_FIELDS = ("service_fee_poisha", "platform_fee_poisha", "tax_poisha", "total_paid_poisha")


def render_invoice_pdf(invoice: dict) -> bytes:
    # Send only template data. Keep amounts as strings so Node can format every poisha exactly.
    payload = {
        "invoice_number": invoice["invoice_number"],
        "booking_id": str(invoice["booking_id"]),
        "customer_name": invoice["customer_name"],
        "customer_email": invoice["customer_email"],
        "provider_name": invoice["provider_name"],
        "stripe_payment_intent_id": invoice["stripe_payment_intent_id"],
        "completed_at": invoice["completed_at"].isoformat(),
        "appointment": str(invoice["appointment_date"]) + "  " + ", ".join(
            f"{SLOTS[n][0]:%H:%M}–{SLOTS[n][1]:%H:%M}" for n in sorted(invoice["slot_numbers"] or [])
        ),
        "resolution": invoice["resolution"],
        "resolution_note": invoice["resolution_note"],
        "stripe_refund_id": invoice["stripe_refund_id"],
        "refund": str(invoice["refund_amount_poisha"]),
        "net": str(invoice["total_paid_poisha"] - invoice["refund_amount_poisha"]),
        "issued_at": invoice["issued_at"].isoformat(),
    }
    for field in AMOUNT_FIELDS:
        payload[field] = str(invoice[field])
    items = invoice["service_items"]
    if isinstance(items, str):
        items = json.loads(items)
    payload["service_items"] = []
    for item in items:
        payload["service_items"].append({
            "service_name": item["service_name"],
            "quantity": item["quantity"],
            "unit_price_poisha": str(item["unit_price_poisha"]),
            "total_poisha": str(item["total_poisha"]),
        })

    result = subprocess.run(
        ["node", str(RENDERER)], input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        capture_output=True, timeout=30, check=True,
    )
    pdf = result.stdout
    if not pdf.startswith(b"%PDF-") or not pdf.rstrip().endswith(b"%%EOF"):
        raise ValueError("The invoice renderer returned an incomplete PDF.")
    return pdf


async def claim_invoice(db: AsyncSession) -> dict | None:
    async with db.begin():
        await db.execute(text("""
            WITH expired AS (
                UPDATE invoices SET pdf_status='failed',pdf_claim_id=NULL,pdf_claimed_at=NULL,pdf_next_attempt_at=NULL
                WHERE pdf_status='rendering' AND pdf_attempts >= 5
                  AND pdf_claimed_at <= clock_timestamp()-INTERVAL '2 minutes'
                RETURNING id
            )
            INSERT INTO invoice_events(invoice_id,event_type,reason) SELECT id,'pdf_failed','claim_expired' FROM expired
        """))
        # Lock just one available invoice. A crashed worker's claim can be replaced after two minutes.
        result = await db.execute(text("""
            WITH next_invoice AS (
                SELECT id, pdf_status
                FROM invoices
                WHERE (pdf_attempts < 5 AND pdf_status IN ('pending', 'failed') AND pdf_next_attempt_at <= clock_timestamp())
                   OR (pdf_status = 'rendering' AND pdf_claimed_at <= clock_timestamp() - INTERVAL '2 minutes')
                ORDER BY issued_at, id
                LIMIT 1
                FOR UPDATE SKIP LOCKED
            )
            UPDATE invoices
            SET pdf_status = 'rendering', pdf_attempts = pdf_attempts + 1, pdf_claim_id = :claim_id, pdf_claimed_at = clock_timestamp()
            FROM next_invoice
            WHERE invoices.id = next_invoice.id
            RETURNING invoices.id, invoices.pdf_claim_id, invoices.invoice_number, invoices.booking_id,
                      invoices.customer_name, invoices.customer_email, invoices.provider_name,
                      invoices.service_items, invoices.stripe_payment_intent_id, invoices.completed_at,
                      invoices.appointment_date,invoices.slot_numbers,invoices.refund_amount_poisha,
                      invoices.stripe_refund_id,invoices.resolution,invoices.resolution_note,
                      invoices.issued_at, invoices.service_fee_poisha, invoices.platform_fee_poisha,
                      invoices.tax_poisha, invoices.total_paid_poisha, next_invoice.pdf_status AS previous_status
        """), {"claim_id": uuid4()})
        row = result.mappings().one_or_none()
        if row is None:
            return None
        if row["previous_status"] == "rendering":
            await db.execute(text("""
                INSERT INTO invoice_events (invoice_id, event_type, reason)
                VALUES (:invoice_id, 'pdf_failed', 'claim_expired')
            """), {"invoice_id": row["id"]})
        return dict(row)


async def save_pdf_result(db: AsyncSession, invoice_id: UUID, claim_id: UUID, pdf: bytes | None) -> None:
    async with db.begin():
        status = "ready"
        event_type = "pdf_generated"
        reason = None
        if pdf is None:
            status = "failed"
            event_type = "pdf_failed"
            reason = "render_failed"

        # A worker whose claim expired cannot replace another worker's result.
        saved = await db.scalar(text("""
            UPDATE invoices
            SET pdf_status = :status, pdf_content = :pdf, pdf_claim_id = NULL, pdf_claimed_at = NULL,
                pdf_next_attempt_at = CASE WHEN :status = 'failed' AND pdf_attempts < 5 THEN clock_timestamp() + INTERVAL '1 minute' END
            WHERE id = :invoice_id AND pdf_status = 'rendering' AND pdf_claim_id = :claim_id
            RETURNING id
        """), {"status": status, "pdf": pdf, "invoice_id": invoice_id, "claim_id": claim_id})
        if saved is not None:
            await db.execute(text("""
                INSERT INTO invoice_events (invoice_id, event_type, reason)
                VALUES (:invoice_id, :event_type, :reason)
            """), {"invoice_id": invoice_id, "event_type": event_type, "reason": reason})
            if status == "ready":
                await queue_ready_invoices(db, invoice_id)


async def process_next_pdf(db: AsyncSession) -> bool:
    invoice = await claim_invoice(db)
    if invoice is None:
        return False
    try:
        # PDF generation runs after the claim commits and holds no database locks.
        pdf = await asyncio.to_thread(render_invoice_pdf, invoice)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
        pdf = None
    await save_pdf_result(db, invoice["id"], invoice["pdf_claim_id"], pdf)
    return True
