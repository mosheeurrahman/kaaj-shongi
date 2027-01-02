from datetime import date, datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel


class CalendarStatusResponse(BaseModel):
    google_configured: bool
    connected: bool
    google_email: str | None = None
    calendar_id: str | None = None
    connected_at: datetime | None = None


class GoogleConnectUrlResponse(BaseModel):
    auth_url: str


class GoogleDisconnectResponse(BaseModel):
    disconnected: bool
    message: str


# -- calendar: Output item returned for each appointment in personal calendar
class CalendarAppointmentItem(BaseModel):
    booking_id: UUID
    status: str
    appointment_date: date
    slot_numbers: list[int]
    start_time: str
    end_time: str
    appointment_at: datetime
    service_names: list[str]
    service_address: str
    counterparty_role: Literal["customer", "provider"]
    counterparty_name: str
    total_amount: float
    google_synced: bool
    google_sync_eligible: bool
    google_event_id: str | None = None


class CalendarAppointmentsResponse(BaseModel):
    count: int
    appointments: list[CalendarAppointmentItem]


class CalendarSyncBookingResponse(BaseModel):
    booking_id: UUID
    synced: bool
    google_event_id: str | None = None
    message: str


class CalendarBulkSyncResponse(BaseModel):
    synced_count: int
    message: str
