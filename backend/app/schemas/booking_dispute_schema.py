from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator, Field, model_validator


DisputeStatus = Literal["awaiting_provider_response", "refund_pending", "pending", "under_review", "resolved", "rejected"]
Settlement = Literal["no_refund", "partial_refund", "full_refund"]
DisputeResolution = Literal[Settlement, "resume_completion", "rework_required", "refund_referral", "dismissed"]
DisputeText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000, pattern=r"^[^\x00]+$")]


class ComplaintDraft(BaseModel):
    intent_id: UUID
    status: str
    description: str
    expires_at: datetime
    attachment_path_present: bool


class SubmitBookingDispute(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: DisputeText


class ResolveBookingDispute(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution: Settlement
    resolution_note: DisputeText
    amount_poisha: int | None = Field(default=None, strict=True, gt=0, le=2**63-1)

    @model_validator(mode="after")
    def check_amount(self):
        if (self.resolution == "partial_refund") != (self.amount_poisha is not None):
            raise ValueError("Specify an amount only for partial refunds.")
        return self

    @field_validator("resolution_note")
    @classmethod
    def require_explanation(cls, note: str) -> str:
        if not any(character.isalnum() for character in note):
            raise ValueError("Describe the reason for the resolution.")
        return note


class DisputeHistoryEvent(BaseModel):
    event: str
    at: datetime
    actor_role: Literal["customer", "provider", "admin"]
    status: DisputeStatus | None = None
    resolution: DisputeResolution | None = None
    attachment_count: int | None = None


class DisputeAttachment(BaseModel):
    url: str | None


class BookingDispute(BaseModel):
    dispute_id: UUID
    booking_id: UUID
    description: str
    status: DisputeStatus
    attachments: list[DisputeAttachment]
    response_deadline: datetime | None = None
    provider_responded_at: datetime | None = None
    provider_response: str | None = None
    provider_attachments: list[DisputeAttachment] | None = None
    decided_at: datetime | None = None
    refund_status: str | None = None
    refund_amount_poisha: int | None = None
    review_started_at: datetime | None
    resolution: DisputeResolution | None
    resolution_note: str | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    history: list[DisputeHistoryEvent]


class BookingDisputes(BaseModel):
    disputes: list[BookingDispute]


class AdminDisputeHistoryEvent(DisputeHistoryEvent):
    actor_id: UUID | None = None


class AdminDisputeSummary(BaseModel):
    dispute_id: UUID
    booking_id: UUID
    customer_id: UUID
    provider_id: UUID
    status: DisputeStatus
    resolution: DisputeResolution | None
    created_at: datetime
    updated_at: datetime


class AdminBookingDispute(BookingDispute):
    customer_id: UUID
    provider_id: UUID
    reviewed_by_admin_id: UUID | None
    decided_by_admin_id: UUID | None = None
    total_amount_poisha: int | None = None
    partial_limit_poisha: int | None = None
    refund_request_id: UUID | None = None
    history: list[AdminDisputeHistoryEvent]


class AdminDisputeCounts(BaseModel):
    awaiting_provider_response: int = 0
    refund_pending: int = 0
    total: int
    pending: int
    under_review: int
    resolved: int
    rejected: int


class AdminDisputePage(BaseModel):
    disputes: list[AdminDisputeSummary]
    page: int
    limit: int
    has_more: bool
    counts: AdminDisputeCounts
