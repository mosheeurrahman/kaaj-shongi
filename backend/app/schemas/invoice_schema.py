from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


InvoicePdfStatus = Literal["pending", "rendering", "ready", "failed"]
InvoiceEmailStatus = Literal["queued", "sending", "accepted", "failed", "uncertain"]


class InvoiceSummary(BaseModel):
    id: UUID
    invoice_number: str
    booking_id: UUID
    issued_at: datetime
    currency: Literal["bdt"]
    total_paid_poisha: int
    refund_amount_poisha: int
    net_paid_poisha: int
    pdf_status: InvoicePdfStatus
    email_status: InvoiceEmailStatus | None
    is_test: Literal[True] = True


class InvoicePage(BaseModel):
    items: list[InvoiceSummary]
    page: int
    limit: int
    has_more: bool


class InvoiceServiceItem(BaseModel):
    service_id: UUID
    service_name: str
    quantity: int
    unit_price_poisha: int
    total_poisha: int


class InvoiceDetails(InvoiceSummary):
    pdf_next_attempt_at: datetime | None
    appointment_date: date | None
    slot_numbers: list[int] | None
    resolution: str | None
    resolution_note: str | None
    dispute_resolved_at: datetime | None
    stripe_refund_id: str | None
    customer_name: str
    customer_email: str
    provider_name: str
    completed_at: datetime
    paid_at: datetime
    service_items: list[InvoiceServiceItem]
    service_fee_poisha: int
    platform_fee_poisha: int
    tax_poisha: int
    stripe_payment_intent_id: str


class InvoiceResendResponse(BaseModel):
    attempt_id: UUID
    status: Literal["queued"] = "queued"
