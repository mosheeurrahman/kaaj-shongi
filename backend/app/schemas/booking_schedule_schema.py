from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StrictBool, model_validator

from app.core.booking_schedule import SLOTS


def iso_calendar_date(value):
    if type(value) is date:
        return value
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            pass
        else:
            if parsed.isoformat() == value:
                return parsed
    raise ValueError("Use a valid calendar date in YYYY-MM-DD format.")


def distinct_ordered_slots(slots: list[int]) -> list[int]:
    if len(slots) != len(set(slots)):
        raise ValueError("Slot numbers must be distinct.")
    return sorted(slots)


CalendarDate = Annotated[date, BeforeValidator(iso_calendar_date)]
SlotNumber = Annotated[int, Field(strict=True, ge=min(SLOTS), le=max(SLOTS))]
SlotNumbers = Annotated[
    list[SlotNumber], Field(min_length=1, max_length=len(SLOTS)), AfterValidator(distinct_ordered_slots)
]


class BookingScheduleInput(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def reject_timestamp_input(cls, data):
        if isinstance(data, dict) and {"appointment_at", "appointment_time"}.intersection(data):
            raise ValueError("Send appointment_date and slot_numbers for scheduling.")
        return data


class BookingScheduleResponse(BaseModel):
    appointment_at: datetime
    appointment_date: date
    slot_numbers: list[int]
    slot_count: int


class ScheduleChange(BaseModel):
    previous_appointment_date: date
    previous_slot_numbers: list[int]
    new_appointment_date: date
    new_slot_numbers: list[int]
    changed_by: Literal["customer"]
    changed_at: datetime


class SlotAvailabilityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    appointment_date: CalendarDate
    slot_number: SlotNumber
    is_available: StrictBool


class DailySlot(BaseModel):
    slot_number: int
    start_time: str
    end_time: str
    status: Literal["free", "pending", "occupied", "blocked"]
    is_elapsed: bool


class AvailabilitySlot(DailySlot):
    is_available: bool
    reason: str | None


class ProviderScheduleSlot(DailySlot):
    can_change: bool
    customer_name: str | None
    booking_id: UUID | None


class ProviderAvailability(BaseModel):
    provider_id: UUID
    appointment_date: date
    is_holiday: bool
    is_date_available: bool
    slots: list[AvailabilitySlot]


class ProviderSchedule(BaseModel):
    appointment_date: date
    is_holiday: bool
    slots: list[ProviderScheduleSlot]
