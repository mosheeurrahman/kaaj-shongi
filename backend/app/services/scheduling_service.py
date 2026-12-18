import logging
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.booking_schedule import (
    ACTIVE_BOOKING_STATUSES as CHANGEABLE_BOOKING_STATUSES,
    ACTIVE_STATUS_SQL as SLOT_RESERVING_STATUS_SQL,
    APPOINTMENT_TIMEZONE,
    MAX_ADVANCE_DAYS,
    MINIMUM_NOTICE_MINUTES,
    SLOTS,
    WEEKLY_HOLIDAY,
    appointment_start_sql,
)


logger = logging.getLogger(__name__)


@asynccontextmanager
async def write_transaction(db):
    try:
        async with db.begin():
            # A separate statement after a provider-lock wait sees committed reservations.
            await db.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
            yield
    except SQLAlchemyError as error:
        logger.error("Booking write failed (%s)", type(error).__name__)
        raise HTTPException(500, "Unable to complete the booking operation.") from error


async def clock(db):
    result = await db.execute(text(f"""
        SELECT instant, instant AT TIME ZONE '{APPOINTMENT_TIMEZONE}' AS local_time
        FROM (SELECT clock_timestamp() AS instant) AS current_clock
    """))
    return result.one()


def validate_date_window(day: date, local_now: datetime) -> None:
    days = (day - local_now.date()).days
    if days < 0:
        raise HTTPException(422, "Appointment date is in the past.")
    if days > MAX_ADVANCE_DAYS:
        raise HTTPException(422, f"Appointment date must be within {MAX_ADVANCE_DAYS} days.")


def validate_schedule(day: date, slots: list[int], local_now: datetime) -> None:
    validate_date_window(day, local_now)
    if day.weekday() == WEEKLY_HOLIDAY:
        raise HTTPException(422, "Friday is a holiday.")
    validate_slot_numbers(slots)
    if datetime.combine(day, SLOTS[min(slots)][0]) <= local_now:
        raise HTTPException(422, "One or more selected slots have already started.")


def validate_slot_numbers(slots: list[int]) -> None:
    if not slots or any(type(slot) is not int or slot not in SLOTS for slot in slots):
        raise HTTPException(422, "Select valid appointment slots.")
    if len(set(slots)) != len(slots):
        raise HTTPException(422, "Slot numbers must be distinct.")


def require_booking_access(booking, account, *, hide_ownership: bool = False) -> None:
    if booking is None:
        raise HTTPException(404, "Booking not found.")
    if account.account_type in ("customer", "provider"):
        if booking[f"{account.account_type}_id"] == account.account_id:
            return
    if hide_ownership:
        raise HTTPException(404, "Booking not found.")
    raise HTTPException(403, "You do not have access to this booking.")


async def lock_provider(db, provider_id: UUID) -> None:
    provider = await db.scalar(
        text("SELECT id FROM providers WHERE id = :provider_id FOR UPDATE"),
        {"provider_id": provider_id},
    )
    if provider is None:
        raise HTTPException(404, "Provider not found.")


async def lock_booking(db, booking_id: UUID, account, *, hide_ownership: bool = False):
    params = {"booking_id": booking_id}
    result = await db.execute(text("""
        SELECT customer_id, provider_id FROM bookings WHERE booking_id = :booking_id
    """), params)
    owner = result.mappings().one_or_none()
    require_booking_access(owner, account, hide_ownership=hide_ownership)
    booking = await lock_booking_row(db, booking_id, owner["provider_id"])
    require_booking_access(booking, account, hide_ownership=hide_ownership)
    return booking


async def lock_booking_row(db, booking_id: UUID, provider_id: UUID):
    """Lock an already authorized booking in provider-then-booking order."""
    await lock_provider(db, provider_id)
    locked = await db.execute(text(f"""
        SELECT b.booking_id, b.customer_id, b.provider_id, b.status,
               b.appointment_date, b.slot_numbers, b.platform_fee, b.tax_amount,
               {appointment_start_sql("b")} AS appointment_at,
               cardinality(b.slot_numbers) AS slot_count
        FROM bookings AS b WHERE b.booking_id = :booking_id FOR UPDATE
    """), {"booking_id": booking_id})
    return locked.mappings().one_or_none()


def require_reschedulable(booking, instant: datetime) -> None:
    if booking["status"] not in CHANGEABLE_BOOKING_STATUSES:
        raise HTTPException(409, "This booking cannot be rescheduled.")
    if booking["status"] == "accepted" and booking["appointment_at"] <= instant:
        raise HTTPException(409, "An accepted booking cannot be rescheduled after it starts.")


def cancellation_restriction(status: str, remaining: timedelta) -> str | None:
    if status not in CHANGEABLE_BOOKING_STATUSES:
        return "Only pending or accepted bookings can be cancelled."
    if remaining < timedelta(minutes=MINIMUM_NOTICE_MINUTES):
        return "Bookings must be cancelled at least two hours in advance."
    return None


async def require_free_slots(db, provider_id, day, slots, *, exclude_booking_id=None) -> None:
    result = await db.execute(text(f"""
        SELECT DISTINCT selected.slot
        FROM bookings AS b
        CROSS JOIN LATERAL unnest(b.slot_numbers) AS selected(slot)
        WHERE b.provider_id = :provider_id AND b.appointment_date = :day
          AND b.status IN {SLOT_RESERVING_STATUS_SQL}
          AND b.slot_numbers && CAST(:slots AS smallint[])
          AND selected.slot = ANY(CAST(:slots AS smallint[]))
          AND b.booking_id IS DISTINCT FROM CAST(:exclude AS uuid)
        ORDER BY selected.slot
    """), {"provider_id": provider_id, "day": day, "slots": slots, "exclude": exclude_booking_id})
    unavailable = list(result.scalars())
    if unavailable:
        raise HTTPException(409, {
            "message": "One or more selected slots are unavailable.",
            "unavailable_slots": unavailable,
        })


async def occupied_slots(db, provider_id, day, *, exclude_booking_id=None, include_customer=False):
    fields = ", b.booking_id, c.name AS customer_name" if include_customer else ""
    customer_join = "JOIN customers c ON c.id = b.customer_id" if include_customer else ""
    result = await db.execute(text(f"""
        SELECT b.status, b.slot_numbers {fields}
        FROM bookings AS b {customer_join}
        WHERE b.provider_id = :provider_id AND b.appointment_date = :day
          AND b.status IN {SLOT_RESERVING_STATUS_SQL}
          AND b.booking_id IS DISTINCT FROM CAST(:exclude AS uuid)
    """), {"provider_id": provider_id, "day": day, "exclude": exclude_booking_id})
    occupied = {}
    for booking in result.mappings():
        for slot in booking["slot_numbers"]:
            if slot in occupied:
                raise HTTPException(409, "The provider schedule contains overlapping active bookings.")
            occupied[slot] = booking
    return occupied


def daily_slots(day, occupied):
    for number, (start, end) in SLOTS.items():
        booking = occupied.get(number)
        status = "free"
        if day.weekday() == WEEKLY_HOLIDAY:
            status = "occupied"
        elif booking:
            status = "pending" if booking["status"] == "pending" else "occupied"
        yield {
            "slot_number": number,
            "start_time": start.strftime("%H:%M"),
            "end_time": end.strftime("%H:%M"),
            "status": status,
        }, booking


async def provider_availability(db, provider_id, day, account, exclude_booking_id):
    if await db.scalar(text("SELECT id FROM providers WHERE id = :id"), {"id": provider_id}) is None:
        raise HTTPException(404, "Provider not found.")
    instant, local_now = await clock(db)
    validate_date_window(day, local_now)
    if exclude_booking_id is not None:
        result = await db.execute(text(f"""
            SELECT b.customer_id, b.provider_id, b.status, {appointment_start_sql("b")} AS appointment_at
            FROM bookings AS b WHERE b.booking_id = :id
        """), {"id": exclude_booking_id})
        booking = result.mappings().one_or_none()
        require_booking_access(booking, account)
        if booking["provider_id"] != provider_id:
            raise HTTPException(403, "The selected booking belongs to a different provider.")
        require_reschedulable(booking, instant)

    holiday = day.weekday() == WEEKLY_HOLIDAY
    occupied = {} if holiday else await occupied_slots(db, provider_id, day, exclude_booking_id=exclude_booking_id)
    slots = []
    for slot, _ in daily_slots(day, occupied):
        start = SLOTS[slot["slot_number"]][0]
        reason = None
        if holiday:
            reason = "Friday is a holiday."
        elif datetime.combine(day, start) <= local_now:
            reason = "This slot has already started."
        elif slot["status"] == "pending":
            reason = "This slot has a pending booking."
        elif slot["status"] == "occupied":
            reason = "This slot is already booked."
        slots.append({**slot, "is_available": reason is None, "reason": reason})
    return {
        "provider_id": provider_id,
        "appointment_date": day,
        "is_holiday": holiday,
        "is_date_available": any(slot["is_available"] for slot in slots),
        "slots": slots,
    }


async def provider_schedule(db, provider_id, day):
    if day is None:
        _, local_now = await clock(db)
        day = local_now.date()
    holiday = day.weekday() == WEEKLY_HOLIDAY
    occupied = {} if holiday else await occupied_slots(db, provider_id, day, include_customer=True)
    return {
        "appointment_date": day,
        "is_holiday": holiday,
        "slots": [
            {**slot, "customer_name": booking["customer_name"] if booking else None,
             "booking_id": booking["booking_id"] if booking else None}
            for slot, booking in daily_slots(day, occupied)
        ],
    }
