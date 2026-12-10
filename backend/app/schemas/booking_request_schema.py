from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

BookingStatus = Literal["pending", "accepted", "declined", "cancelled"]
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


class BookingSummary(BaseModel):
    booking_id: UUID
    customer_id: UUID
    customer_name: str
    appointment_at: datetime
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
    problem_description: str
    attachment_paths: list[str]


class BookingDetails(BaseModel):
    booking_id: UUID
    customer: BookingContact
    provider: BookingContact
    appointment_at: datetime
    service_address: str
    status: BookingStatus
    created_at: datetime
    services: list[BookedService]
    subtotal: Decimal
    platform_fee: Decimal
    tax_amount: Decimal
    final_total: Decimal


class BookingStatusUpdate(BaseModel):
    booking_id: UUID
    status: BookingStatus


class BookingStatusUpdateWithReason(BookingStatusUpdate):
    reason: str


class BookingHistoryRecord(BaseModel):
    id: UUID
    status: BookingStatus
    changed_by: Literal["customer", "provider"]
    changed_at: datetime
    reason: str | None


class BookingHistoryResponse(BookingStatusUpdate):
    history: list[BookingHistoryRecord]


class BookingError(BaseModel):
    detail: str


class ProviderBookingSummary(BaseModel):
    total: int
    pending: int
    accepted: int
    declined: int
    cancelled: int


class CustomerBookedService(BaseModel):
    service_id: UUID
    service_name: str
    agreed_price: Decimal


class CustomerBooking(BaseModel):
    booking_id: UUID
    provider_id: UUID
    provider_name: str
    appointment_at: datetime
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


class CancellationEligibility(BaseModel):
    booking_id: UUID
    status: BookingStatus
    appointment_at: datetime
    can_cancel: bool
    minutes_remaining: int = Field(description="Whole minutes remaining, rounded down.")
    minimum_notice_minutes: int
    reason: str | None
