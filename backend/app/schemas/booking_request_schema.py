
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.booking_lifecycle import BookingStatus
from app.schemas.booking_schedule_schema import BookingScheduleResponse, ScheduleChange

AccountType = Literal["customer", "provider", "admin"]
Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"^[^\x00]+$")
]


class BookingAccount(BaseModel):
    account_type: AccountType
    account_id: UUID


class DeclineBookingRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"reason": "I am unavailable at that time."}]}
    )

    reason: Reason = Field(description="Reason for declining the booking.")


class CancelBookingRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"reason": "The appointment is no longer needed."}]}
    )

    reason: Reason = Field(description="Reason for cancelling the booking.")


class BookingSummary(BookingScheduleResponse):
    booking_id: UUID
    customer_id: UUID
    customer_name: str
    service_address: str
    status: BookingStatus
    service_count: int
    subtotal: Decimal
    platform_fee: Decimal
    tax_amount: Decimal
    final_total: Decimal
    created_at: datetime


class BookingPage(BaseModel):
    page: int
    limit: int
    total: int
    total_pages: int


class BookingRequestsResponse(BookingPage):
    bookings: list[BookingSummary]


class BookingContact(BaseModel):
    id: UUID
    name: str
    email: str
    phone_no: str | None


class BookedService(BaseModel):
    id: UUID
    service_id: UUID
    service_name: str
    agreed_price: Decimal
    service_total: Decimal
    problem_description: str
    attachment_paths: list[str]


class BookingDetails(BookingScheduleResponse):
    booking_id: UUID
    customer: BookingContact
    provider: BookingContact
    service_address: str
    status: BookingStatus
    created_at: datetime
    services: list[BookedService]
    schedule_history: list[ScheduleChange]
    subtotal: Decimal
    platform_fee: Decimal
    tax_amount: Decimal
    final_total: Decimal


ServiceProgressStatus = Literal["on_the_way", "in_progress", "awaiting_otp"]


class UpdateServiceProgressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ServiceProgressStatus


class BookingStatusUpdate(BaseModel):
    booking_id: UUID
    status: BookingStatus


OtpDeliveryStatus = Literal["pending", "sent", "failed", "unknown"]


class CompletionOtpAction(BaseModel):
    outcome: Literal["issued", "cooldown", "blocked", "incorrect"]
    delivery_status: OtpDeliveryStatus | None = None
    expires_at: datetime | None = None
    resend_available_at: datetime | None = None
    retry_after_seconds: int | None = None
    remaining_attempts: int | None = None


class BookingProgressUpdate(BookingStatusUpdate):
    otp: CompletionOtpAction | None = None


class CompletionResendResponse(BookingStatusUpdate):
    otp: CompletionOtpAction


class CompletionOtpError(BaseModel):
    detail: str | CompletionOtpAction


class BookingCompletionStatus(BookingStatusUpdate):
    completion_method: Literal["otp", "admin_settlement", "legacy"] | None = None
    otp_status: Literal["none", "active", "expired", "blocked", "invalidated", "verified"]
    delivery_status: OtpDeliveryStatus | None
    expires_at: datetime | None
    resend_allowed: bool
    resend_cooldown_seconds: int
    resend_limit_reached: bool
    block_remaining_seconds: int
    verification_allowed: bool
    dispute_restricted: bool
    dispute_active: bool
    rework_required: bool
    refund_referral: bool
    fresh_otp_allowed: bool


class VerifyBookingOtpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    otp: Annotated[str, StringConstraints(strict=True, min_length=6, max_length=6, pattern=r"^[0-9]{6}$")] = Field(
        repr=False, description="Six ASCII digits. Leading zeros are preserved.",
    )


class BookingStatusUpdateWithReason(BookingStatusUpdate):
    reason: str


class BookingHistoryRecord(BaseModel):
    id: UUID
    status: BookingStatus
    changed_by: Literal["customer", "provider", "admin"]
    changed_at: datetime
    reason: str | None


class BookingHistoryResponse(BookingStatusUpdate):
    history: list[BookingHistoryRecord]


class BookingActivityBase(BaseModel):
    activity_id: str
    occurred_at: datetime
    actor_role: str | None = None
    actor_id: UUID | None = None


class BookingStatusActivity(BookingActivityBase):
    activity_type: Literal["status_changed"]
    previous_status: BookingStatus | None = None
    new_status: BookingStatus
    reason: str | None = None


class BookingScheduleActivity(BookingActivityBase):
    activity_type: Literal["schedule_changed"]
    schedule_change: ScheduleChange


BookingProgressActivity = Annotated[
    BookingStatusActivity | BookingScheduleActivity,
    Field(discriminator="activity_type"),
]


class ProviderProgressEligibility(BaseModel):
    next_status: ServiceProgressStatus | None = None
    blocked_reason: str | None = None


class BookingProgressSnapshot(BookingStatusUpdate):
    appointment_at: datetime
    appointment_date: date
    slot_numbers: list[int]
    schedule_revision: int = Field(ge=0)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_seconds: int | None = Field(default=None, ge=0)
    activities: list[BookingProgressActivity]
    provider_progress: ProviderProgressEligibility | None = None


class ActiveProviderBooking(BookingSummary):
    provider_progress: ProviderProgressEligibility


class ActiveProviderBookingsResponse(BookingPage):
    bookings: list[ActiveProviderBooking]


class CustomerBookingNotification(BaseModel):
    id: str
    booking_id: UUID
    status: BookingStatus
    changed_at: datetime
    service_name: str


class CustomerBookingNotificationsResponse(BaseModel):
    notifications: list[CustomerBookingNotification]


class BookingError(BaseModel):
    detail: str


class UnavailableSlots(BaseModel):
    message: str
    unavailable_slots: list[int]


class BookingConflict(BaseModel):
    detail: str | UnavailableSlots


class ProviderBookingSummary(BaseModel):
    total: int
    pending: int
    accepted: int
    on_the_way: int
    in_progress: int
    awaiting_otp: int
    completed: int
    declined: int
    cancelled: int


class CustomerBookedService(BaseModel):
    service_id: UUID
    service_name: str
    agreed_price: Decimal
    service_total: Decimal


class CustomerBooking(BookingScheduleResponse):
    booking_id: UUID
    provider_id: UUID
    provider_name: str
    service_address: str
    services: list[CustomerBookedService]
    subtotal: Decimal
    platform_fee: Decimal
    tax_amount: Decimal
    final_total: Decimal
    status: BookingStatus
    created_at: datetime


class CustomerBookingsResponse(BookingPage):
    bookings: list[CustomerBooking]


class CancellationEligibility(BookingScheduleResponse):
    booking_id: UUID
    status: BookingStatus
    can_cancel: bool
    minutes_remaining: int = Field(description="Whole minutes remaining, rounded down.")
    minimum_notice_minutes: int
    reason: str | None
