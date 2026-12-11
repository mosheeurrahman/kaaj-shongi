import logging
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.booking_schedule import MINIMUM_NOTICE_MINUTES, appointment_start_sql
from app.database import engine
from app.services.booking_pricing_service import booked_prices, pricing
from app.services.calendar_sync_service import remove_booking_from_calendars, sync_booking_accepted
from app.services.scheduling_service import (
    cancellation_restriction,
    clock,
    lock_booking,
    require_booking_access,
    require_free_slots,
    validate_slot_numbers,
    write_transaction,
)


logger = logging.getLogger(__name__)


@asynccontextmanager
async def booking_transaction(*, write=False):
    try:
        async with engine.connect() as connection:
            async with (write_transaction(connection) if write else connection.begin()):
                yield connection
    except (SQLAlchemyError, OSError) as error:
        logger.error("Booking database operation failed (%s)", type(error).__name__)
        raise HTTPException(500, "Unable to complete the booking operation.") from error


def require_provider(account):
    if account.account_type != "provider":
        raise HTTPException(403, "Only providers can perform this booking operation.")


def page_query(role):
    contact_table = "customers" if role == "provider" else "providers"
    contact_role = "customer" if role == "provider" else "provider"
    item_columns = "COUNT(*) AS service_count" if role == "provider" else """
        COALESCE(jsonb_agg(jsonb_build_object(
            'service_id', i.service_id, 'service_name', s.service_name,
            'agreed_price', CAST(i.agreed_price AS text)
        ) ORDER BY i.id), '[]'::jsonb) AS services
    """
    service_join = "" if role == "provider" else "JOIN services AS s ON s.service_id = i.service_id"
    return text(f"""
        WITH matching AS (
            SELECT booking_id, customer_id, provider_id, appointment_date, slot_numbers,
                   service_address, status, platform_fee, tax_amount, created_at
            FROM bookings WHERE {role}_id = :account_id
              AND (CAST(:status AS varchar) IS NULL OR status = :status)
        ),
        paged AS (
            SELECT * FROM matching ORDER BY created_at DESC, booking_id DESC
            LIMIT :limit OFFSET :offset
        )
        SELECT totals.total, p.*, c.name AS {contact_role}_name, items.*,
               {appointment_start_sql("p")} AS appointment_at, cardinality(p.slot_numbers) AS slot_count
        FROM (SELECT COUNT(*) AS total FROM matching) AS totals
        LEFT JOIN paged AS p ON TRUE
        LEFT JOIN {contact_table} AS c ON c.id = p.{contact_role}_id
        LEFT JOIN LATERAL (
            SELECT {item_columns}, COALESCE(SUM(i.agreed_price), 0.00) AS base_subtotal
            FROM booking_items AS i {service_join} WHERE i.booking_id = p.booking_id
        ) AS items ON TRUE ORDER BY p.created_at DESC, p.booking_id DESC
    """)


PROVIDER_PAGE = page_query("provider")
CUSTOMER_PAGE = page_query("customer")


async def booking_page(account, status, page, limit):
    role = account.account_type
    async with booking_transaction() as connection:
        result = await connection.execute(
            PROVIDER_PAGE if role == "provider" else CUSTOMER_PAGE,
            {"account_id": account.account_id, "status": status, "page": page, "limit": limit,
             "offset": min((page - 1) * limit, 2**63 - 1)},
        )
        rows = result.mappings().all()
    total = rows[0]["total"]
    bookings = []
    for row in rows:
        if row["booking_id"] is None:
            continue
        booking = dict(row)
        if role == "customer":
            services, amounts = booked_prices(booking["services"], booking)
            booking["services"] = services
        else:
            amounts = pricing(booking["base_subtotal"], booking["slot_count"],
                              platform_fee=booking["platform_fee"], tax_amount=booking["tax_amount"])
        bookings.append({**booking, **amounts})
    return {"bookings": bookings, "page": page, "limit": limit, "total": total,
            "total_pages": (total + limit - 1) // limit}


async def get_booking_summary(account):
    require_provider(account)
    async with booking_transaction() as connection:
        result = await connection.execute(text("""
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE status = 'pending') AS pending,
                   COUNT(*) FILTER (WHERE status = 'accepted') AS accepted,
                   COUNT(*) FILTER (WHERE status = 'declined') AS declined,
                   COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled
            FROM bookings WHERE provider_id = :id
        """), {"id": account.account_id})
        return dict(result.mappings().one())


async def get_booking_details(booking_id, account):
    async with booking_transaction() as connection:
        result = await connection.execute(text(f"""
            SELECT b.booking_id, b.customer_id, b.provider_id, b.appointment_date, b.slot_numbers,
                   cardinality(b.slot_numbers) AS slot_count, {appointment_start_sql("b")} AS appointment_at,
                   b.schedule_history, b.service_address, b.status, b.created_at, b.platform_fee, b.tax_amount,
                   c.name AS customer_name, c.email AS customer_email, c.phone_no AS customer_phone_no,
                   p.name AS provider_name, p.email AS provider_email, p.phone_no AS provider_phone_no
            FROM bookings AS b JOIN customers AS c ON c.id = b.customer_id
            JOIN providers AS p ON p.id = b.provider_id
            WHERE b.booking_id = :id
        """), {"id": booking_id})
        booking = result.mappings().one_or_none()
        require_booking_access(booking, account)
        items = await connection.execute(text("""
            SELECT i.id, i.service_id, s.service_name, i.agreed_price, i.problem_description, i.attachment_paths
            FROM booking_items AS i JOIN services AS s ON s.service_id = i.service_id
            WHERE i.booking_id = :id ORDER BY i.id
        """), {"id": booking_id})
        services, amounts = booked_prices(items.mappings(), booking)
    contacts = {
        role: {field: booking[f"{role}_{field}"] for field in ("id", "name", "email", "phone_no")}
        for role in ("customer", "provider")
    }
    return {**booking, **contacts, "services": services, **amounts}


async def get_booking_history(booking_id, account):
    async with booking_transaction() as connection:
        result = await connection.execute(text("""
            SELECT b.customer_id, b.provider_id, b.status AS booking_status, h.id, h.status,
                   CASE WHEN h.changed_by_customer THEN 'customer' ELSE 'provider' END AS changed_by,
                   h.changed_at, h.reason
            FROM bookings AS b LEFT JOIN booking_status_history AS h ON h.booking_id = b.booking_id
            WHERE b.booking_id = :id ORDER BY h.changed_at, h.id
        """), {"id": booking_id})
        rows = result.mappings().all()
    booking = rows[0] if rows else None
    require_booking_access(booking, account)
    return {"booking_id": booking_id, "status": booking["booking_status"],
            "history": [row for row in rows if row["id"] is not None]}


async def record_status(db, booking_id, status, actor, *, changed_at, reason=None):
    await db.execute(text("""
        INSERT INTO booking_status_history (booking_id, status, changed_by_customer, reason, changed_at)
        VALUES (:id, :status, :customer, :reason, :changed_at)
    """), {"id": booking_id, "status": status, "customer": actor == "customer", "reason": reason,
           "changed_at": changed_at})


async def save_status(connection, booking_id, status, account, instant, reason=None):
    await connection.execute(text("UPDATE bookings SET status = :status WHERE booking_id = :id"),
                             {"id": booking_id, "status": status})
    await record_status(connection, booking_id, status, account.account_type, reason=reason, changed_at=instant)
    return {"booking_id": booking_id, "status": status, **({"reason": reason} if reason is not None else {})}


async def accept_booking(booking_id, account):
    require_provider(account)
    async with booking_transaction(write=True) as connection:
        booking = await lock_booking(connection, booking_id, account)
        if booking["status"] != "pending":
            raise HTTPException(409, "Only pending bookings can be accepted.")
        instant, _ = await clock(connection)
        if booking["appointment_at"] <= instant:
            raise HTTPException(409, "The appointment time has already passed.")
        validate_slot_numbers(booking["slot_numbers"])
        await require_free_slots(connection, account.account_id, booking["appointment_date"],
                                 booking["slot_numbers"], exclude_booking_id=booking_id)
        updated = await save_status(connection, booking_id, "accepted", account, instant)
    await sync_booking_accepted(booking_id)
    return updated


async def decline_booking(booking_id, account, reason):
    require_provider(account)
    async with booking_transaction(write=True) as connection:
        booking = await lock_booking(connection, booking_id, account)
        if booking["status"] != "pending":
            raise HTTPException(409, "Only pending bookings can be declined.")
        instant, _ = await clock(connection)
        return await save_status(connection, booking_id, "declined", account, instant, reason)


async def cancel_booking(booking_id, account, reason):
    async with booking_transaction(write=True) as connection:
        booking = await lock_booking(connection, booking_id, account)
        instant, _ = await clock(connection)
        restriction = cancellation_restriction(booking["status"], booking["appointment_at"] - instant)
        if restriction:
            raise HTTPException(409, restriction)
        updated = await save_status(connection, booking_id, "cancelled", account, instant, reason)
    await remove_booking_from_calendars(booking_id)
    return updated


async def get_cancellation_eligibility(booking_id, account):
    async with booking_transaction() as connection:
        result = await connection.execute(text(f"""
            SELECT b.customer_id, b.provider_id, b.status, b.appointment_date, b.slot_numbers,
                   cardinality(b.slot_numbers) AS slot_count, {appointment_start_sql("b")} AS appointment_at
            FROM bookings AS b WHERE b.booking_id = :id
        """), {"id": booking_id})
        booking = result.mappings().one_or_none()
        require_booking_access(booking, account)
        instant, _ = await clock(connection)
    remaining = booking["appointment_at"] - instant
    reason = cancellation_restriction(booking["status"], remaining)
    return {
        **booking, "booking_id": booking_id, "can_cancel": reason is None,
        "minutes_remaining": remaining // timedelta(minutes=1),
        "minimum_notice_minutes": MINIMUM_NOTICE_MINUTES, "reason": reason,
    }
