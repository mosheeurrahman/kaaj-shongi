from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.core.booking_lifecycle import BookingStatus


PaymentStatus = Literal["unpaid", "pending", "paid", "partially_refunded", "refunded"]


class CheckoutSummary(BaseModel):
    booking_id: UUID
    booking_status: BookingStatus
    payment_status: PaymentStatus
    currency: str
    service_subtotal_poisha: int
    platform_fee_poisha: int
    tax_amount_poisha: int
    total_amount_poisha: int
    can_checkout: bool
    checkout_blocked_reason: str | None
    checkout_session_id: str | None = None
    checkout_waiting_confirmation: bool = False


class CheckoutSession(BaseModel):
    booking_id: UUID
    checkout_session_id: str
    checkout_url: str


class CancelCheckout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checkout_session_id: Annotated[str, StringConstraints(pattern=r"^cs_test_[a-zA-Z0-9_]+$", max_length=255)]


RefundStatus = Literal["pending", "approved", "rejected", "processing", "succeeded", "failed"]


class CreateRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class ReviewRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    review_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None


class RefundRequest(BaseModel):
    id: UUID
    booking_id: UUID
    customer_id: UUID
    reason: str
    status: RefundStatus
    amount_poisha: int
    currency: str
    review_note: str | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RefundRequestPage(BaseModel):
    items: list[RefundRequest]
    page: int
    limit: int
    has_more: bool


class PaymentTransaction(BaseModel):
    id: UUID
    booking_id: UUID
    refund_request_id: UUID | None
    kind: Literal["checkout", "refund"]
    dispute_related: bool
    status: Literal["pending", "succeeded", "failed", "cancelled", "expired"]
    payment_status: PaymentStatus
    amount_poisha: int
    currency: str
    stripe_checkout_session_id: str | None
    stripe_payment_intent_id: str | None
    stripe_refund_id: str | None
    card_failure_count: int
    last_error_message: str | None
    created_at: datetime
    updated_at: datetime


class PaymentTransactionPage(BaseModel):
    items: list[PaymentTransaction]
    page: int
    limit: int
    has_more: bool
