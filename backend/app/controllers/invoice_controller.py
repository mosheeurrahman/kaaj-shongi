import re

from fastapi import Response

from app.schemas.invoice_schema import InvoiceResendResponse
from app.services import invoice_email_service, invoice_service


async def list_invoices(customer_id, db, page, limit, booking_id):
    return await invoice_service.list_customer_invoices(db, customer_id, page, limit, booking_id)


async def get_invoice(invoice_id, customer_id, db):
    return await invoice_service.get_customer_invoice(db, customer_id, invoice_id)


async def download_invoice(invoice_id, customer_id, db):
    invoice_number, pdf = await invoice_service.get_customer_invoice_pdf(db, customer_id, invoice_id)
    filename = re.sub(r"[^A-Za-z0-9_-]", "-", invoice_number) + ".pdf"
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "private, no-store",
    })


async def resend_invoice(invoice_id, customer_id, db):
    attempt_id = await invoice_email_service.queue_invoice_resend(db, customer_id, invoice_id)
    return InvoiceResendResponse(attempt_id=attempt_id)
