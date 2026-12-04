from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class BookingQuoteRequest(BaseModel):
    service_ids: list[UUID] = Field(min_length=1)


class QuotedService(BaseModel):
    service_id: UUID
    service_name: str
    agreed_price: str


class BookingQuoteResponse(BaseModel):
    quote_token: str
    expires_at: datetime
    provider_id: UUID
    services: list[QuotedService]
    subtotal: str
    platform_fee: str
    tax_amount: str
    total_amount: str


class BookingServiceInput(BaseModel):
    service_id: UUID
    problem_description: str


class CreateBookingRequest(BaseModel):
    appointment_at: datetime
    service_address: str
    services: list[BookingServiceInput] = Field(min_length=1)
    quote_token: str = Field(min_length=1)


class SignedAttachment(BaseModel):
    attachment_path: str
    signed_url: str


class BookingAttachmentsResponse(BaseModel):
    booking_id: UUID
    service_id: UUID
    expires_in: int
    attachments: list[SignedAttachment]
