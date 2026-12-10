import logging
from contextlib import asynccontextmanager
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.sql.elements import TextClause

from app.database import engine
from app.schemas.booking_request_schema import BookingAccount, BookingStatus

logger = logging.getLogger(__name__)


@asynccontextmanager
async def booking_transaction():
    try:
        async with engine.begin() as connection:
            yield connection
    except (SQLAlchemyError, OSError) as error:
        logger.error("Booking database operation failed (%s)", type(error).__name__)
        raise HTTPException(500, "Unable to complete the booking operation.") from error


def require_provider(account: BookingAccount) -> None:
    if account.account_type != "provider":
        raise HTTPException(403, "Only providers can perform this booking operation.")


def require_booking_access(booking, account: BookingAccount) -> None:
    if booking is None:
        raise HTTPException(404, "Booking not found.")
    # Customer and provider IDs can overlap, so ownership also depends on role.
    if account.account_type in ("customer", "provider"):
        if booking[f"{account.account_type}_id"] == account.account_id:
            return
    raise HTTPException(403, "You do not have access to this booking.")


PAGED_BOOKINGS = """
    WITH matching AS (
        SELECT booking_id, customer_id, provider_id, appointment_at,
               service_address, status, platform_fee, tax_amount, created_at
        FROM bookings
        WHERE {owner_column} = :account_id
          AND (CAST(:status AS varchar) IS NULL OR status = :status)
    ),
    paged AS (
        SELECT *
        FROM matching
        ORDER BY created_at DESC, booking_id DESC
        LIMIT :limit OFFSET :offset
    )
"""

PROVIDER_BOOKING_PAGE = text(
    PAGED_BOOKINGS.format(owner_column="provider_id")
    + """
    SELECT totals.total, p.*, c.name AS customer_name,
           items.service_count, items.subtotal,
           items.subtotal + p.platform_fee + p.tax_amount AS final_total
    FROM (SELECT COUNT(*) AS total FROM matching) AS totals
    LEFT JOIN paged AS p ON TRUE
    LEFT JOIN customers AS c ON c.id = p.customer_id
    LEFT JOIN LATERAL (
        SELECT COUNT(*) AS service_count,
               COALESCE(SUM(agreed_price), 0.00) AS subtotal
        FROM booking_items WHERE booking_id = p.booking_id
    ) AS items ON TRUE
    ORDER BY p.created_at DESC, p.booking_id DESC
    """
)

CUSTOMER_BOOKING_PAGE = text(
    PAGED_BOOKINGS.format(owner_column="customer_id")
    + """
    SELECT totals.total, p.*, pr.name AS provider_name,
           items.services, items.subtotal,
           items.subtotal + p.platform_fee + p.tax_amount AS final_total
    FROM (SELECT COUNT(*) AS total FROM matching) AS totals
    LEFT JOIN paged AS p ON TRUE
    LEFT JOIN providers AS pr ON pr.id = p.provider_id
    LEFT JOIN LATERAL (
        SELECT COALESCE(SUM(i.agreed_price), 0.00) AS subtotal,
               COALESCE(
                   jsonb_agg(jsonb_build_object(
                       'service_id', i.service_id,
                       'service_name', s.service_name,
                       'agreed_price', CAST(i.agreed_price AS text)
                   ) ORDER BY i.id), '[]'::jsonb
               ) AS services
        FROM booking_items AS i
        JOIN services AS s ON s.service_id = i.service_id
        WHERE i.booking_id = p.booking_id
    ) AS items ON TRUE
    ORDER BY p.created_at DESC, p.booking_id DESC
    """
)

MINIMUM_NOTICE_MINUTES = 120


async def booking_page(
    query: TextClause, account_id: UUID, status: BookingStatus | None, page: int, limit: int
) -> dict:
    # Count and page share one PostgreSQL snapshot, including when a page is empty.
    async with booking_transaction() as connection:
        result = await connection.execute(
            query,
            {
                "account_id": account_id,
                "status": status,
                "limit": limit,
                "offset": min((page - 1) * limit, 2**63 - 1),
            },
        )
        rows = result.mappings().all()

    total = rows[0]["total"]
    return {
        "bookings": [row for row in rows if row["booking_id"] is not None],
        "page": page,
        "limit": limit,
        "total": total,
        "total_pages": (total + limit - 1) // limit,
    }


async def get_booking_requests(
    account: BookingAccount, status: BookingStatus | None, page: int, limit: int
) -> dict:
    require_provider(account)
    return await booking_page(PROVIDER_BOOKING_PAGE, account.account_id, status, page, limit)


async def get_my_bookings(
    account: BookingAccount, status: BookingStatus | None, page: int, limit: int
) -> dict:
    if account.account_type != "customer":
        raise HTTPException(403, "Only customers can perform this booking operation.")
    return await booking_page(CUSTOMER_BOOKING_PAGE, account.account_id, status, page, limit)


async def get_booking_summary(account: BookingAccount) -> dict:
    require_provider(account)
    async with booking_transaction() as connection:
        result = await connection.execute(
            text("""
                SELECT COUNT(*) AS total,
                       COUNT(*) FILTER (WHERE status = 'pending') AS pending,
                       COUNT(*) FILTER (WHERE status = 'accepted') AS accepted,
                       COUNT(*) FILTER (WHERE status = 'declined') AS declined,
                       COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled
                FROM bookings
                WHERE provider_id = :provider_id
            """),
            {"provider_id": account.account_id},
        )
        return dict(result.mappings().one())


async def get_booking_details(booking_id: UUID, account: BookingAccount) -> dict:
    async with booking_transaction() as connection:
        result = await connection.execute(
            text("""
                SELECT b.booking_id, b.customer_id, b.provider_id,
                       b.appointment_at, b.service_address, b.status, b.created_at,
                       b.platform_fee, b.tax_amount,
                       c.name AS customer_name, c.email AS customer_email,
                       c.phone_no AS customer_phone_no,
                       p.name AS provider_name, p.email AS provider_email,
                       p.phone_no AS provider_phone_no
                FROM bookings AS b
                JOIN customers AS c ON c.id = b.customer_id
                JOIN providers AS p ON p.id = b.provider_id
                WHERE b.booking_id = :booking_id
            """),
            {"booking_id": booking_id},
        )
        booking = result.mappings().one_or_none()
        require_booking_access(booking, account)

        result = await connection.execute(
            text("""
                SELECT i.id, i.service_id, s.service_name, i.agreed_price,
                       i.problem_description, i.attachment_paths
                FROM booking_items AS i
                JOIN services AS s ON s.service_id = i.service_id
                WHERE i.booking_id = :booking_id
                ORDER BY i.id
            """),
            {"booking_id": booking_id},
        )
        services = result.mappings().all()

    subtotal = sum((item["agreed_price"] for item in services), Decimal("0.00"))
    return {
        **booking,
        "customer": {
            "id": booking["customer_id"],
            "name": booking["customer_name"],
            "email": booking["customer_email"],
            "phone_no": booking["customer_phone_no"],
        },
        "provider": {
            "id": booking["provider_id"],
            "name": booking["provider_name"],
            "email": booking["provider_email"],
            "phone_no": booking["provider_phone_no"],
        },
        "services": services,
        "subtotal": subtotal,
        "final_total": subtotal + booking["platform_fee"] + booking["tax_amount"],
    }


async def get_booking_history(booking_id: UUID, account: BookingAccount) -> dict:
    async with booking_transaction() as connection:
        result = await connection.execute(
            text("""
                SELECT b.customer_id, b.provider_id, b.status AS booking_status,
                       h.id, h.status,
                       CASE WHEN h.changed_by_customer THEN 'customer'
                            ELSE 'provider' END AS changed_by,
                       h.changed_at, h.reason
                FROM bookings AS b
                LEFT JOIN booking_status_history AS h ON h.booking_id = b.booking_id
                WHERE b.booking_id = :booking_id
                ORDER BY h.changed_at, h.id
            """),
            {"booking_id": booking_id},
        )
        rows = result.mappings().all()
        booking = rows[0] if rows else None
        require_booking_access(booking, account)

    return {
        "booking_id": booking_id,
        "status": booking["booking_status"],
        "history": [row for row in rows if row["id"] is not None],
    }


async def lock_booking(
    connection: AsyncConnection, booking_id: UUID, account: BookingAccount
):
    result = await connection.execute(
        text("""
            SELECT customer_id, provider_id, status, appointment_at
            FROM bookings
            WHERE booking_id = :booking_id
            FOR UPDATE
        """),
        {"booking_id": booking_id},
    )
    booking = result.mappings().one_or_none()
    require_booking_access(booking, account)
    return booking


async def database_now(connection: AsyncConnection):
    # The wall clock includes time spent waiting for a row lock.
    return await connection.scalar(text("SELECT clock_timestamp()"))


async def save_status(
    connection: AsyncConnection,
    booking_id: UUID,
    status: BookingStatus,
    account: BookingAccount,
    reason: str | None = None,
) -> dict:
    # A failed history insert also rolls back the booking update.
    await connection.execute(
        text("UPDATE bookings SET status = :status WHERE booking_id = :booking_id"),
        {"status": status, "booking_id": booking_id},
    )
    await connection.execute(
        text("""
            INSERT INTO booking_status_history
                (booking_id, status, changed_by_customer, reason, changed_at)
            VALUES
                (:booking_id, :status, :changed_by_customer, :reason, clock_timestamp())
        """),
        {
            "booking_id": booking_id,
            "status": status,
            "changed_by_customer": account.account_type == "customer",
            "reason": reason,
        },
    )
    response = {"booking_id": booking_id, "status": status}
    if reason is not None:
        response["reason"] = reason
    return response


async def accept_booking(booking_id: UUID, account: BookingAccount) -> dict:
    require_provider(account)
    async with booking_transaction() as connection:
        # Under READ COMMITTED, the conflict check sees any acceptance that
        # committed while this request waited for the provider lock.
        await connection.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
        await connection.execute(
            text("SELECT id FROM providers WHERE id = :provider_id FOR UPDATE"),
            {"provider_id": account.account_id},
        )
        booking = await lock_booking(connection, booking_id, account)
        if booking["status"] != "pending":
            raise HTTPException(409, "Only pending bookings can be accepted.")
        if booking["appointment_at"] <= await database_now(connection):
            raise HTTPException(409, "The appointment time has already passed.")

        conflict = await connection.scalar(
            text("""
                SELECT EXISTS (
                    SELECT 1 FROM bookings
                    WHERE provider_id = :provider_id
                      AND appointment_at = :appointment_at
                      AND status = 'accepted'
                      AND booking_id <> :booking_id
                )
            """),
            {
                "provider_id": account.account_id,
                "appointment_at": booking["appointment_at"],
                "booking_id": booking_id,
            },
        )
        if conflict:
            raise HTTPException(409, "You already have an accepted booking at that time.")

        return await save_status(connection, booking_id, "accepted", account)


async def decline_booking(booking_id: UUID, account: BookingAccount, reason: str) -> dict:
    require_provider(account)
    async with booking_transaction() as connection:
        booking = await lock_booking(connection, booking_id, account)
        if booking["status"] != "pending":
            raise HTTPException(409, "Only pending bookings can be declined.")

        return await save_status(connection, booking_id, "declined", account, reason)


def cancellation_restriction(status: BookingStatus, remaining: timedelta) -> str | None:
    if status not in ("pending", "accepted"):
        return "Only pending or accepted bookings can be cancelled."
    if remaining < timedelta(minutes=MINIMUM_NOTICE_MINUTES):
        return "Bookings must be cancelled at least two hours in advance."
    return None


async def get_cancellation_eligibility(booking_id: UUID, account: BookingAccount) -> dict:
    async with booking_transaction() as connection:
        result = await connection.execute(
            text("""
                SELECT customer_id, provider_id, status, appointment_at
                FROM bookings
                WHERE booking_id = :booking_id
            """),
            {"booking_id": booking_id},
        )
        booking = result.mappings().one_or_none()
        require_booking_access(booking, account)
        remaining = booking["appointment_at"] - await database_now(connection)

    reason = cancellation_restriction(booking["status"], remaining)
    return {
        "booking_id": booking_id,
        "status": booking["status"],
        "appointment_at": booking["appointment_at"],
        "can_cancel": reason is None,
        "minutes_remaining": remaining // timedelta(minutes=1),
        "minimum_notice_minutes": MINIMUM_NOTICE_MINUTES,
        "reason": reason,
    }


async def cancel_booking(booking_id: UUID, account: BookingAccount, reason: str) -> dict:
    async with booking_transaction() as connection:
        booking = await lock_booking(connection, booking_id, account)
        remaining = booking["appointment_at"] - await database_now(connection)
        restriction = cancellation_restriction(booking["status"], remaining)
        if restriction is not None:
            raise HTTPException(409, restriction)

        return await save_status(connection, booking_id, "cancelled", account, reason)
