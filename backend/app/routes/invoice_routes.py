import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user, wake_queue_after_success
from app.database import get_db
from app.schemas.invoice_schema import InvoiceDetails, InvoicePage, InvoiceResendResponse
from app.services import invoice_email_service, invoice_service


router = APIRouter(prefix="/api/invoices", tags=["Invoices"])


async def require_invoice_customer(current_user: dict = Depends(get_current_user)) -> UUID:
    if current_user["role"] != "customer":
        raise HTTPException(403, "Only customers can access their invoices.")
    return current_user["user_id"]


CustomerId = Annotated[UUID, Depends(require_invoice_customer)]
DatabaseSession = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=InvoicePage)
async def list_invoices(
    customer_id: CustomerId, db: DatabaseSession,
    page: int = Query(1, ge=1, le=1_000_000), limit: int = Query(20, ge=1, le=100),
    booking_id: UUID | None = None,
):
    return await invoice_service.list_customer_invoices(db, customer_id, page, limit, booking_id)


@router.get("/{invoice_id}", response_model=InvoiceDetails)
async def get_invoice(invoice_id: UUID, customer_id: CustomerId, db: DatabaseSession):
    return await invoice_service.get_customer_invoice(db, customer_id, invoice_id)


@router.get(
    "/{invoice_id}/pdf", response_class=Response,
    responses={200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}},
)
async def download_invoice(invoice_id: UUID, customer_id: CustomerId, db: DatabaseSession):
    invoice_number, pdf = await invoice_service.get_customer_invoice_pdf(db, customer_id, invoice_id)
    filename = re.sub(r"[^A-Za-z0-9_-]", "-", invoice_number) + ".pdf"
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "private, no-store",
    })


@router.post("/{invoice_id}/resend", dependencies=[Depends(wake_queue_after_success)], response_model=InvoiceResendResponse, status_code=status.HTTP_202_ACCEPTED)
async def resend_invoice(invoice_id: UUID, customer_id: CustomerId, db: DatabaseSession):
    attempt_id = await invoice_email_service.queue_invoice_resend(db, customer_id, invoice_id)
    return InvoiceResendResponse(attempt_id=attempt_id)
