import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def create_paid_booking_invoice(
    db: AsyncSession, payment_id: UUID, checkout_transaction_id: UUID, stripe_event_id: str,
) -> UUID | None:
    # The payment handler holds the booking lock and has saved the Stripe receipt in this transaction.
    # Older accounts may have blank names. Use a label so they can still receive an invoice.
    result = await db.execute(text("""
        SELECT bookings.booking_id, payments.id AS payment_id,
               transactions.id AS checkout_transaction_id, transactions.stripe_payment_intent_id,
               CASE WHEN customers.name ~ '[^[:space:]]' THEN customers.name ELSE 'Customer' END AS customer_name,
               customers.email AS customer_email,
               CASE WHEN providers.name ~ '[^[:space:]]' THEN providers.name ELSE 'Service provider' END AS provider_name,
               f.completed_at, f.paid_at, f.settlement_dispute_id, bookings.appointment_date, bookings.slot_numbers,
               f.refund_poisha AS refund_amount_poisha,f.stripe_refund_id,f.resolved_at AS dispute_resolved_at,
               f.resolution,f.resolution_note, payments.currency,
               payments.service_subtotal_poisha AS service_fee_poisha, payments.platform_fee_poisha,
               payments.tax_amount_poisha AS tax_poisha, payments.total_amount_poisha AS total_paid_poisha
        FROM payments
        JOIN bookings ON bookings.booking_id = payments.booking_id
        JOIN customers ON customers.id = bookings.customer_id
        JOIN providers ON providers.id = bookings.provider_id
        JOIN confirmed_booking_finances f ON f.payment_id=payments.id
        JOIN transactions ON transactions.id=f.checkout_transaction_id
        WHERE payments.id=:payment_id AND f.checkout_transaction_id=:checkout_transaction_id
          AND f.stripe_event_id=:stripe_event_id
    """), {
        "payment_id": payment_id, "checkout_transaction_id": checkout_transaction_id,
        "stripe_event_id": stripe_event_id,
    })
    payment = result.mappings().one_or_none()
    if payment is None:
        return None

    service_items = await load_invoice_items(db, payment["booking_id"])
    invoice_data = dict(payment)
    invoice_data["service_items"] = json.dumps(service_items, ensure_ascii=False)
    invoice_id = await db.scalar(text("""
        INSERT INTO invoices (
            booking_id, payment_id, checkout_transaction_id, stripe_payment_intent_id,
            customer_name, customer_email, provider_name, service_items,
            settlement_dispute_id,appointment_date,slot_numbers,refund_amount_poisha,stripe_refund_id,
            dispute_resolved_at,resolution,resolution_note,
            completed_at, paid_at, currency, service_fee_poisha, platform_fee_poisha, tax_poisha, total_paid_poisha
        ) VALUES (
            :booking_id, :payment_id, :checkout_transaction_id, :stripe_payment_intent_id,
            :customer_name, :customer_email, :provider_name, CAST(:service_items AS jsonb),
            :settlement_dispute_id,:appointment_date,:slot_numbers,:refund_amount_poisha,:stripe_refund_id,
            :dispute_resolved_at,:resolution,:resolution_note,
            :completed_at, :paid_at, :currency, :service_fee_poisha, :platform_fee_poisha, :tax_poisha, :total_paid_poisha
        )
        ON CONFLICT (booking_id) DO NOTHING
        RETURNING id
    """), invoice_data)
    if invoice_id is not None:
        await db.execute(text("""
            INSERT INTO invoice_events (invoice_id, event_type) VALUES (:invoice_id, 'created')
        """), {"invoice_id": invoice_id})
    return invoice_id


async def load_invoice_items(db: AsyncSession, booking_id: UUID) -> list[dict]:
    result = await db.execute(text("""
        SELECT services.service_id, services.service_name, cardinality(bookings.slot_numbers) AS quantity,
               CAST(booking_items.agreed_price * 100 AS bigint) AS unit_price_poisha
        FROM booking_items
        JOIN bookings ON bookings.booking_id = booking_items.booking_id
        JOIN services ON services.service_id = booking_items.service_id
        WHERE booking_items.booking_id = :booking_id
        ORDER BY services.service_name, services.service_id
    """), {"booking_id": booking_id})
    items = []
    for row in result.mappings():
        item = dict(row)
        item["service_id"] = str(item["service_id"])
        item["total_poisha"] = item["unit_price_poisha"] * item["quantity"]
        items.append(item)
    return items


INVOICE_SUMMARY_COLUMNS = """
    invoices.id, invoices.invoice_number, invoices.booking_id, invoices.issued_at,
    invoices.currency, invoices.total_paid_poisha, invoices.refund_amount_poisha,
    invoices.total_paid_poisha-invoices.refund_amount_poisha AS net_paid_poisha, invoices.pdf_status, email.status AS email_status
"""

INVOICE_CUSTOMER_QUERY = """
    FROM invoices
    JOIN bookings ON bookings.booking_id = invoices.booking_id
    LEFT JOIN LATERAL (
        SELECT status FROM invoice_email_attempts
        WHERE invoice_id = invoices.id
        ORDER BY created_at DESC, id DESC LIMIT 1
    ) AS email ON TRUE
    WHERE bookings.customer_id = :customer_id
"""


async def list_customer_invoices(
    db: AsyncSession, customer_id: UUID, page: int, limit: int, booking_id: UUID | None = None,
) -> dict:
    query = "SELECT " + INVOICE_SUMMARY_COLUMNS + INVOICE_CUSTOMER_QUERY
    parameters = {"customer_id": customer_id, "fetch_count": limit + 1, "offset": (page - 1) * limit}
    if booking_id is not None:
        query += " AND invoices.booking_id = :booking_id"
        parameters["booking_id"] = booking_id

    result = await db.execute(text(query + """
        ORDER BY invoices.issued_at DESC, invoices.id DESC
        LIMIT :fetch_count OFFSET :offset
    """), parameters)
    rows = result.mappings().all()
    return {"items": rows[:limit], "page": page, "limit": limit, "has_more": len(rows) > limit}


async def get_customer_invoice(db: AsyncSession, customer_id: UUID, invoice_id: UUID) -> dict:
    result = await db.execute(text("SELECT " + INVOICE_SUMMARY_COLUMNS + """,
        invoices.pdf_next_attempt_at, invoices.customer_name, invoices.customer_email, invoices.provider_name,
        invoices.appointment_date,invoices.slot_numbers,invoices.stripe_refund_id,invoices.dispute_resolved_at,
        invoices.resolution,invoices.resolution_note,
        invoices.completed_at, invoices.paid_at, invoices.service_items, invoices.service_fee_poisha,
        invoices.platform_fee_poisha, invoices.tax_poisha, invoices.stripe_payment_intent_id
    """ + INVOICE_CUSTOMER_QUERY + " AND invoices.id = :invoice_id"), {
        "customer_id": customer_id, "invoice_id": invoice_id,
    })
    row = result.mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Invoice not found.")

    invoice = dict(row)
    if isinstance(invoice["service_items"], str):
        invoice["service_items"] = json.loads(invoice["service_items"])
    return invoice


async def get_customer_invoice_pdf(db: AsyncSession, customer_id: UUID, invoice_id: UUID) -> tuple[str, bytes]:
    result = await db.execute(text("""
        SELECT invoices.invoice_number, invoices.pdf_status, invoices.pdf_content
        FROM invoices
        JOIN bookings ON bookings.booking_id = invoices.booking_id
        WHERE invoices.id = :invoice_id AND bookings.customer_id = :customer_id
    """), {"customer_id": customer_id, "invoice_id": invoice_id})
    invoice = result.mappings().one_or_none()
    if invoice is None:
        raise HTTPException(404, "Invoice not found.")
    if invoice["pdf_status"] != "ready":
        raise HTTPException(409, "The invoice PDF is not ready yet.")
    return invoice["invoice_number"], invoice["pdf_content"]
