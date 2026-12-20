
import json
import logging
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.booking_lifecycle import transition_error
from app.core.booking_schedule import MINIMUM_NOTICE_MINUTES, appointment_start_sql
from app.database import engine
from app.services.booking_pricing_service import booked_prices, pricing
from app.services.calendar_sync_service import remove_booking_from_calendars, sync_booking_accepted
from app.services.chat_service import ensure_conversation_for_booking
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

# Migration 007 keeps the initial in_progress row unique. Rework transitions
# come from dispute history, with one event per actual transition timestamp.
_REWORK_HISTORY_SQL = """
    SELECT DISTINCT ON (changed_at)
           d.dispute_id AS id, (event.entry ->> 'at')::timestamptz AS changed_at,
           'Service resumed after dispute review.'::text AS reason, d.provider_id AS actor_id
    FROM public.booking_disputes AS d
    CROSS JOIN LATERAL jsonb_array_elements(d.history) AS event(entry)
    WHERE d.booking_id = b.booking_id AND event.entry ->> 'event' = 'rework_started'
    ORDER BY changed_at, d.dispute_id
"""

_BOOKING_HISTORY_SQL = f"""
    SELECT id, status, changed_by_customer, changed_at, reason, transition_order
    FROM booking_status_history WHERE booking_id = b.booking_id
    UNION ALL
    SELECT id, 'in_progress', FALSE, changed_at, reason, 0::bigint
    FROM ({_REWORK_HISTORY_SQL}) AS rework
"""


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
              AND (NOT :active_only OR status IN ('accepted', 'on_the_way', 'in_progress', 'awaiting_otp'))
        ),
        paged AS (
            SELECT * FROM matching ORDER BY created_at DESC, booking_id DESC
            LIMIT :limit OFFSET :offset
        )
        SELECT totals.total, p.*, c.name AS {contact_role}_name, items.*, statement_timestamp() AS eligibility_at,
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


async def booking_page(account, status, page, limit, *, active_only=False):
    role = account.account_type
    async with booking_transaction() as connection:
        result = await connection.execute(
            PROVIDER_PAGE if role == "provider" else CUSTOMER_PAGE,
            {"account_id": account.account_id, "status": status, "limit": limit, "active_only": active_only,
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
                   COUNT(*) FILTER (WHERE status = 'on_the_way') AS on_the_way,
                   COUNT(*) FILTER (WHERE status = 'in_progress') AS in_progress,
                   COUNT(*) FILTER (WHERE status = 'awaiting_otp') AS awaiting_otp,
                   COUNT(*) FILTER (WHERE status = 'completed') AS completed,
                   COUNT(*) FILTER (WHERE status = 'declined') AS declined,
                   COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled
            FROM bookings WHERE provider_id = :id
        """), {"id": account.account_id})
        return dict(result.mappings().one())


async def provider_progress_eligibility(booking):
    if booking["status"] == "awaiting_otp":
        async with booking_transaction() as connection:
            dispute = await completion_dispute_state(connection, booking["booking_id"])
        if dispute["rework_required"] and not (dispute["dispute_active"] or dispute["refund_referral"]):
            return {"next_status": "in_progress", "blocked_reason": None}
        return {"next_status": None, "blocked_reason": completion_dispute_error(dispute)}

    next_status = {
        "accepted": "on_the_way", "on_the_way": "in_progress", "in_progress": "awaiting_otp",
    }.get(booking["status"])
    if next_status is None:
        return {"next_status": None, "blocked_reason": None}

    restriction = transition_error(
        booking["status"], next_status, appointment_start=booking["appointment_at"], now=booking["eligibility_at"],
        slot_numbers=booking["slot_numbers"],
    )
    if restriction is None and next_status == "awaiting_otp":
        async with booking_transaction() as connection:
            restriction = completion_dispute_error(await completion_dispute_state(connection, booking["booking_id"]))
    return {"next_status": None if restriction else next_status, "blocked_reason": restriction}


async def get_active_provider_bookings(account, page, limit):
    require_provider(account)
    data = await booking_page(account, None, page, limit, active_only=True)
    for booking in data["bookings"]:
        booking["provider_progress"] = await provider_progress_eligibility(booking)
    return data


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
        result = await connection.execute(text(f"""
            SELECT b.customer_id, b.provider_id, b.status AS booking_status, h.id, h.status,
                   CASE WHEN h.changed_by_customer IS NULL THEN 'admin' WHEN h.changed_by_customer THEN 'customer' ELSE 'provider' END AS changed_by,
                   h.changed_at, h.reason
            FROM bookings AS b LEFT JOIN LATERAL ({_BOOKING_HISTORY_SQL}) AS h ON TRUE
            WHERE b.booking_id = :id ORDER BY h.changed_at, h.transition_order
        """), {"id": booking_id})
        rows = result.mappings().all()
    booking = rows[0] if rows else None
    require_booking_access(booking, account)
    return {"booking_id": booking_id, "status": booking["booking_status"],
            "history": [row for row in rows if row["id"] is not None]}


async def get_booking_progress(booking_id, account):
    async with booking_transaction() as connection:
        result = await connection.execute(text(f"""
            SELECT b.booking_id, b.status, b.appointment_date, b.slot_numbers,
                   {appointment_start_sql("b")} AS appointment_at,
                   jsonb_array_length(b.schedule_history) AS schedule_revision,
                   statement_timestamp() AS eligibility_at,
                   execution.started_at, execution.completed_at,
                   (SELECT max(h.changed_at) FROM booking_status_history h WHERE h.booking_id=b.booking_id
                       AND h.status='awaiting_otp' AND EXISTS (
                           SELECT FROM booking_status_history settled WHERE settled.booking_id=b.booking_id
                               AND settled.settlement_dispute_id IS NOT NULL)) AS work_finished_at,
                   COALESCE((
                       SELECT jsonb_agg(
                           jsonb_build_object(
                               'activity_id', a.activity_id,
                               'activity_type', a.activity_type,
                               'occurred_at', a.occurred_at,
                               'actor_role', a.actor_role,
                               'actor_id', a.actor_id
                           ) || CASE WHEN a.activity_type = 'status_changed' THEN
                               jsonb_build_object(
                                   'previous_status', a.previous_status,
                                   'new_status', a.new_status,
                                   'reason', a.reason
                               )
                           ELSE jsonb_build_object('schedule_change', a.schedule_change)
                           END
                           -- Show the slot change before its associated status reset.
                           ORDER BY a.occurred_at, a.activity_group, a.activity_order
                       )
                       FROM (
                           SELECT activity_id, activity_type, occurred_at, actor_role, actor_id,
                                  previous_status, new_status, reason, schedule_change, activity_group, activity_order
                           FROM service_activities WHERE booking_id = b.booking_id
                           UNION ALL
                           SELECT 'rework:' || id::text, 'status_changed', changed_at, 'provider', actor_id,
                                  'awaiting_otp', 'in_progress', reason, NULL::jsonb, 1, 0::bigint
                           FROM ({_REWORK_HISTORY_SQL}) AS rework
                       ) AS a
                   ), '[]'::jsonb) AS activities
            FROM bookings AS b
            LEFT JOIN service_execution_records AS execution ON execution.booking_id = b.booking_id
            WHERE b.booking_id = :id
              AND (
                  (CAST(:role AS text) = 'customer' AND b.customer_id = :account_id)
                  OR (CAST(:role AS text) = 'provider' AND b.provider_id = :account_id)
              )
        """), {"id": booking_id, "role": account.account_type, "account_id": account.account_id})
        progress = result.mappings().one_or_none()

    if progress is None:
        raise HTTPException(404, "Booking not found.")

    started_at = progress["started_at"]
    completed_at = progress["completed_at"]
    duration_seconds = None
    if started_at is not None and completed_at is not None:
        duration_seconds = int(((progress.get("work_finished_at") or completed_at) - started_at).total_seconds())
    provider_progress = None
    if account.account_type == "provider":
        provider_progress = await provider_progress_eligibility(progress)
    return {**progress, "duration_seconds": duration_seconds, "provider_progress": provider_progress}


async def get_customer_booking_notifications(account, limit=20):
    if account.account_type != "customer":
        raise HTTPException(403, "Only customers can view booking notifications.")
    if not 1 <= limit <= 100:
        raise HTTPException(422, "Notification limit must be between 1 and 100.")

    async with booking_transaction() as connection:
        result = await connection.execute(text(f"""
            SELECT
                'status:' || h.id::text AS id,
                b.booking_id,
                h.status,
                h.changed_at,
                COALESCE(
                    (
                        SELECT string_agg(s.service_name, ', ' ORDER BY bi.id)
                        FROM booking_items AS bi
                        JOIN services AS s ON s.service_id = bi.service_id
                        WHERE bi.booking_id = b.booking_id
                    ),
                    'Your booked service'
                ) AS service_name
            FROM bookings AS b CROSS JOIN LATERAL ({_BOOKING_HISTORY_SQL}) AS h
            WHERE b.customer_id = :account_id
              AND h.changed_by_customer IS NOT TRUE
            ORDER BY h.changed_at DESC, h.transition_order DESC
            LIMIT :limit
        """), {"account_id": account.account_id, "limit": limit})
        return {"notifications": [dict(row) for row in result.mappings()]}


async def record_status(
    db, booking_id, status, actor, *, changed_at, reason=None, previous_status=None, actor_id=None
):
    await db.execute(text("""
        INSERT INTO booking_status_history (
            booking_id, status, changed_by_customer, reason, changed_at, previous_status, actor_id
        )
        VALUES (:id, :status, :customer, :reason, :changed_at, :previous_status, :actor_id)
    """), {"id": booking_id, "status": status, "customer": actor == "customer", "reason": reason,
           "changed_at": changed_at, "previous_status": previous_status, "actor_id": actor_id})


async def save_status(connection, booking_id, status, account, instant, *, previous_status, reason=None):
    await connection.execute(text("UPDATE bookings SET status = :status WHERE booking_id = :id"),
                             {"id": booking_id, "status": status})
    await record_status(
        connection, booking_id, status, account.account_type, changed_at=instant,
        reason=reason, previous_status=previous_status, actor_id=account.account_id,
    )
    return {"booking_id": booking_id, "status": status, **({"reason": reason} if reason is not None else {})}


async def completion_dispute_state(connection, booking_id):
    result = await connection.execute(text("""
        SELECT
            COALESCE(bool_or(status IN ('pending', 'under_review','awaiting_provider_response','refund_pending')), FALSE)
            OR EXISTS (SELECT FROM booking_dispute_intents WHERE booking_id=:id
                AND status IN ('checkout_pending','reconciliation_required')) AS dispute_active,
            COALESCE(bool_or(status = 'resolved' AND resolution = 'refund_referral'), FALSE) AS refund_referral,
            COALESCE(bool_or(
                status = 'resolved' AND resolution = 'rework_required'
                AND NOT (history @> '[{"event":"rework_started"}]'::jsonb)
            ), FALSE) AS rework_required
        FROM public.booking_disputes WHERE booking_id = :id
    """), {"id": booking_id})
    return dict(result.mappings().one())


def completion_dispute_error(dispute):
    if dispute["dispute_active"]:
        return "An unresolved dispute prevents booking completion."
    if dispute["refund_referral"]:
        return "A refund referral prevents booking completion."
    if dispute["rework_required"]:
        return "Additional work is required before booking completion."
    return None


async def _resume_disputed_work(connection, booking_id, account, instant):
    dispute = await completion_dispute_state(connection, booking_id)
    if dispute["dispute_active"] or dispute["refund_referral"] or not dispute["rework_required"]:
        raise HTTPException(409, completion_dispute_error(dispute) or "This booking has no rework to resume.")
    history = json.dumps([{
        "event": "rework_started", "at": instant.isoformat(),
        "actor_role": "provider", "actor_id": str(account.account_id),
    }])
    await connection.execute(text("""
        UPDATE public.booking_disputes
        SET history = history || CAST(:history AS jsonb)
        WHERE booking_id = :id AND status = 'resolved' AND resolution = 'rework_required'
          AND NOT (history @> '[{"event":"rework_started"}]'::jsonb)
    """), {"id": booking_id, "history": history})
    # The dispute audit event records this transition without replacing the original start.
    await connection.execute(text("UPDATE bookings SET status = :status WHERE booking_id = :id"),
                             {"id": booking_id, "status": "in_progress"})
    return {"booking_id": booking_id, "status": "in_progress"}


async def complete_service_execution(connection, booking_id, instant):
    completed_booking_id = await connection.scalar(text("""
        UPDATE service_execution_records SET completed_at = :instant
        WHERE booking_id = :id AND completed_at IS NULL AND started_at <= :instant
        RETURNING booking_id
    """), {"id": booking_id, "instant": instant})
    if completed_booking_id is None:
        raise HTTPException(409, "The service has no open execution record that can be completed.")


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
        updated = await save_status(
            connection, booking_id, "accepted", account, instant, previous_status=booking["status"],
        )
    await sync_booking_accepted(booking_id)
    await ensure_conversation_for_booking(booking_id)
    return updated


async def decline_booking(booking_id, account, reason):
    require_provider(account)
    async with booking_transaction(write=True) as connection:
        booking = await lock_booking(connection, booking_id, account)
        if booking["status"] != "pending":
            raise HTTPException(409, "Only pending bookings can be declined.")
        instant, _ = await clock(connection)
        return await save_status(
            connection, booking_id, "declined", account, instant, previous_status=booking["status"], reason=reason,
        )


async def cancel_booking(booking_id, account, reason):
    async with booking_transaction(write=True) as connection:
        booking = await lock_booking(connection, booking_id, account)
        instant, _ = await clock(connection)
        restriction = cancellation_restriction(booking["status"], booking["appointment_at"] - instant)
        if restriction:
            raise HTTPException(409, restriction)
        updated = await save_status(
            connection, booking_id, "cancelled", account, instant, previous_status=booking["status"], reason=reason,
        )
    await remove_booking_from_calendars(booking_id)
    return updated


async def update_service_progress(booking_id, account, next_status):
    require_provider(account)
    if next_status not in ("on_the_way", "in_progress"):
        raise HTTPException(422, "Select a valid service progress status.")

    async with booking_transaction(write=True) as connection:
        booking = await lock_booking(connection, booking_id, account)
        instant, _ = await clock(connection)
        current_status = booking["status"]
        appointment_start = booking["appointment_at"]

        if current_status == "awaiting_otp" and next_status == "in_progress":
            return await _resume_disputed_work(connection, booking_id, account, instant)

        restriction = transition_error(
            current_status, next_status, appointment_start=appointment_start, now=instant,
            slot_numbers=booking["slot_numbers"],
        )
        if restriction:
            raise HTTPException(409, restriction)

        if next_status == "in_progress":
            await connection.execute(text("""
                INSERT INTO service_execution_records (booking_id, started_at)
                VALUES (:id, :instant)
            """), {"id": booking_id, "instant": instant})
        return await save_status(
            connection, booking_id, next_status, account, instant, previous_status=current_status,
        )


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
