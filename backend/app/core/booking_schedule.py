from datetime import time


SLOTS = {
    1: (time(9), time(11)),
    2: (time(12), time(14)),
    3: (time(15), time(17)),
    4: (time(18), time(20)),
}
APPOINTMENT_TIMEZONE = "Asia/Dhaka"
MAX_ADVANCE_DAYS = 30
WEEKLY_HOLIDAY = 4
MINIMUM_NOTICE_MINUTES = 120
ACTIVE_BOOKING_STATUSES = ("pending", "accepted")
SLOT_RESERVING_STATUSES = ("pending", "accepted", "on_the_way", "in_progress", "awaiting_otp", "completed")

# Keep the existing export name for the scheduling queries.
ACTIVE_STATUS_SQL = "(" + ", ".join(f"'{status}'" for status in SLOT_RESERVING_STATUSES) + ")"


def appointment_start_sql(alias: str) -> str:
    """Build the legacy response timestamp from a fixed, internal table alias."""
    starts = ", ".join(f"TIME '{hours[0].isoformat()}'" for hours in SLOTS.values())
    first_slot = f"(SELECT min(slot) FROM unnest({alias}.slot_numbers) AS selected(slot))"
    return (
        f"({alias}.appointment_date + (ARRAY[{starts}])[{first_slot}]) "
        f"AT TIME ZONE '{APPOINTMENT_TIMEZONE}'"
    )
