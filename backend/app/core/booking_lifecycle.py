from datetime import datetime
from typing import Literal


BookingStatus = Literal[
    "pending",
    "accepted",
    "on_the_way",
    "in_progress",
    "completed",
    "declined",
    "cancelled",
]

_ALLOWED_TRANSITIONS = {
    "pending": ("accepted", "declined", "cancelled"),
    "accepted": ("pending", "on_the_way", "cancelled"),
    "on_the_way": ("in_progress",),
    "in_progress": ("completed",),
    "completed": (),
    "declined": (),
    "cancelled": (),
}


def transition_error(
    current_status: str,
    next_status: str,
    *,
    appointment_start: datetime | None = None,
    now: datetime | None = None,
    payment_verified: bool | None = None,
) -> str | None:
    """Return the reason a transition is blocked, or None if it is allowed."""
    if next_status not in _ALLOWED_TRANSITIONS.get(current_status, ()):
        return "This booking cannot move to the requested status."

    if next_status != "in_progress":
        return None

    if (
        appointment_start is None
        or now is None
        or appointment_start.utcoffset() is None
        or now.utcoffset() is None
    ):
        return "The scheduled start time could not be verified."

    if now < appointment_start:
        return "Service can only start at or after the scheduled appointment time."

    if payment_verified is None:
        return "Payment verification is currently unavailable."

    if payment_verified is not True:
        return "Successful payment is required before starting the service."

    return None
