from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.booking_schedule_schema import BookingScheduleInput, CalendarDate, SlotNumbers


class BookingEstimateRequest(BaseModel):
    booking_id: UUID


class BookingQuoteRequest(BaseModel):
    service_ids: list[UUID] = Field(min_length=1)
    appointment_date: CalendarDate | None = None
    slot_numbers: SlotNumbers | None = None


class BookingServiceInput(BaseModel):
    service_id: UUID
    problem_description: str


class CreateBookingRequest(BookingScheduleInput):
    appointment_date: CalendarDate
    slot_numbers: SlotNumbers
    service_address: str
    services: list[BookingServiceInput] = Field(min_length=1)
    quote_token: str


class BookingProblemUpdate(BaseModel):
    service_id: UUID
    problem_description: str


class UpdateBookingRequest(BookingScheduleInput):
    appointment_date: CalendarDate | None = None
    slot_numbers: SlotNumbers | None = None
    service_address: str | None = None
    problem_descriptions: list[BookingProblemUpdate] = Field(default_factory=list)
