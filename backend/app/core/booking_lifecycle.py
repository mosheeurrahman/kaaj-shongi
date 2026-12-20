from datetime import datetime, timedelta

from app.core.booking_schedule import SLOTS
from typing import Literal


BookingStatus = Literal[
    "pending",
    "accepted",
    "on_the_way",
    "in_progress",
    "awaiting_otp",
    "completed",
    "declined",
    "cancelled",
]

_ALLOWED_TRANSITIONS = {
    "pending": ("accepted", "declined", "cancelled"),
    "accepted": ("pending", "on_the_way", "cancelled"),
    "on_the_way": ("in_progress",),
    "in_progress": ("awaiting_otp",),
    "awaiting_otp": ("completed",),
    "completed": (),
    "declined": (),
    "cancelled": (),
}


def transition_error(
    current_status: str,
    next_status: str,
    *,
    appointment_start: datetime | None = None,
    slot_numbers: list[int] | None = None,
    now: datetime | None = None,
) -> str | None:
    """Return the reason a transition is blocked, or None if it is allowed."""
    if next_status not in _ALLOWED_TRANSITIONS.get(current_status, ()):
        return "This booking cannot move to the requested status."

    if next_status not in ("on_the_way", "in_progress"):
        return None

    if (
        appointment_start is None
        or now is None
        or appointment_start.utcoffset() is None
        or now.utcoffset() is None
    ):
        return "The scheduled start time could not be verified."

    if slot_numbers:
        start = SLOTS[min(slot_numbers)][0]
        end = SLOTS[max(slot_numbers)][1]
        if now >= appointment_start + timedelta(hours=end.hour-start.hour, minutes=end.minute-start.minute):
            return "All reserved slots have ended."
    if next_status == "on_the_way":
        if now < appointment_start - timedelta(hours=1):
            return "Travel can begin up to one hour before the appointment."
        return None
    if now < appointment_start:
        return "Service can only start at or after the scheduled appointment time."

    return None
