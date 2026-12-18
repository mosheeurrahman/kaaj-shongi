import csv
from io import StringIO
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.booking_schedule import APPOINTMENT_TIMEZONE
from app.schemas.provider_earnings_schema import EarningsFilters, EarningsJob, EarningsPeriod


CURRENCY = "bdt"
AMOUNT_TOTALS = """
    COALESCE(sum(gross_poisha), 0) AS gross_poisha,
    COALESCE(sum(commission_poisha), 0) AS commission_poisha,
    COALESCE(sum(refund_poisha), 0) AS refund_poisha,
    COALESCE(sum(net_poisha), 0) AS net_poisha
"""
JOB_TOTALS = f"""
    {AMOUNT_TOTALS},
    count(*) AS paid_completed_jobs,
    COALESCE(round(avg(net_poisha)), 0) AS average_net_poisha
"""
HISTORY_ORDER = "ORDER BY paid_at DESC, booking_id DESC"


async def record_earning(db: AsyncSession, payment_id: UUID) -> None:
    await db.execute(text("SELECT record_provider_earnings(:payment_id, :rate_bps)"), {
        "payment_id": payment_id,
        "rate_bps": settings.provider_commission_bps,
    })


async def record_refund(db: AsyncSession, payment_id: UUID) -> None:
    await db.execute(text("SELECT record_provider_earning_refunds(:payment_id)"), {"payment_id": payment_id})


def _params(provider_id: UUID, filters: EarningsFilters) -> dict:
    return {
        "provider_id": provider_id,
        "start_date": filters.start_date,
        "end_date": filters.end_date,
        "category_id": filters.category_id,
    }


def _date_conditions(column: str, filters: EarningsFilters) -> str:
    conditions = ""
    if filters.start_date is not None:
        conditions += (
            f" AND {column} >= "
            f"(CAST(:start_date AS date)::timestamp AT TIME ZONE '{APPOINTMENT_TIMEZONE}')"
        )
    if filters.end_date is not None:
        conditions += (
            f" AND {column} < "
            f"((CAST(:end_date AS date) + 1)::timestamp AT TIME ZONE '{APPOINTMENT_TIMEZONE}')"
        )
    return conditions


def _job_rows(filters: EarningsFilters) -> str:
    amounts = "e"
    category_join = ""
    if filters.category_id is not None:
        amounts = "c"
        category_join = """
            JOIN provider_earning_categories c ON c.booking_id = e.booking_id AND c.category_id = :category_id
        """
    return f"""
        SELECT e.booking_id, e.payment_id, e.checkout_transaction_id, r.refund_transaction_id,
               e.currency, CASE WHEN r.booking_id IS NULL THEN 'paid' ELSE 'refunded' END AS payment_status,
               e.completed_at, e.paid_at, r.refunded_at, e.commission_bps,
               {amounts}.gross_poisha, {amounts}.commission_poisha,
               CASE WHEN r.booking_id IS NOT NULL
                    THEN {amounts}.gross_poisha - {amounts}.commission_poisha ELSE 0 END AS refund_poisha,
               CASE WHEN r.booking_id IS NULL
                    THEN {amounts}.gross_poisha - {amounts}.commission_poisha ELSE 0 END AS net_poisha
        FROM provider_earnings e
        LEFT JOIN provider_earning_refunds r USING (booking_id)
        {category_join}
        WHERE e.provider_id = :provider_id
        {_date_conditions("e.paid_at", filters)}
    """


def _completed_jobs(filters: EarningsFilters) -> str:
    category_condition = ""
    if filters.category_id is not None:
        category_condition = """
            AND (
                EXISTS (
                    SELECT 1 FROM provider_earning_categories c
                    WHERE c.booking_id = b.booking_id AND c.category_id = :category_id
                )
                OR (
                    e.booking_id IS NULL
                    AND EXISTS (
                        SELECT 1 FROM booking_items bi JOIN services s USING (service_id)
                        WHERE bi.booking_id = b.booking_id AND s.category_id = :category_id
                    )
                )
            )
        """
    return f"""
        SELECT count(*) FROM bookings b
        LEFT JOIN provider_earnings e ON e.booking_id = b.booking_id
        LEFT JOIN service_execution_records execution ON execution.booking_id = b.booking_id
        LEFT JOIN booking_status_history h ON h.booking_id = b.booking_id AND h.status = 'completed'
        LEFT JOIN otps otp ON otp.booking_id = b.booking_id
             AND otp.type = 'booking_completion' AND otp.status = 'verified'
        WHERE b.provider_id = :provider_id AND b.status = 'completed'
        {_date_conditions("COALESCE(e.completed_at, execution.completed_at, otp.verified_at, h.changed_at)", filters)}
        {category_condition}
    """


async def get_summary(db: AsyncSession, provider_id: UUID, filters: EarningsFilters):
    result = await db.execute(text(f"""
        WITH lifetime AS (SELECT {JOB_TOTALS} FROM ({_job_rows(EarningsFilters())}) AS jobs),
             filtered AS (SELECT {JOB_TOTALS} FROM ({_job_rows(filters)}) AS jobs)
        SELECT row_to_json(lifetime) AS lifetime, row_to_json(filtered) AS filtered,
               ({_completed_jobs(filters)}) AS completed_jobs
        FROM lifetime CROSS JOIN filtered
    """), _params(provider_id, filters))
    return {"currency": CURRENCY, **result.mappings().one()}


async def get_series(db: AsyncSession, provider_id: UUID, filters: EarningsFilters, period: EarningsPeriod):
    result = await db.execute(text(f"""
        SELECT date_trunc(:period, paid_at AT TIME ZONE '{APPOINTMENT_TIMEZONE}')::date AS period_start,
               {AMOUNT_TOTALS}, count(*) AS paid_completed_jobs
        FROM ({_job_rows(filters)}) AS jobs
        GROUP BY period_start ORDER BY period_start
    """), {**_params(provider_id, filters), "period": period})
    return {"currency": CURRENCY, "period": period, "items": result.mappings().all()}


async def get_categories(db: AsyncSession, provider_id: UUID, filters: EarningsFilters, limit: int):
    category_condition = "WHERE c.category_id = :category_id" if filters.category_id is not None else ""
    result = await db.execute(text(f"""
        SELECT c.category_id, (array_agg(c.category_name ORDER BY jobs.paid_at DESC, jobs.booking_id DESC))[1]
                   AS category_name,
               sum(c.gross_poisha) AS gross_poisha, sum(c.commission_poisha) AS commission_poisha,
               sum(CASE WHEN jobs.payment_status = 'refunded'
                        THEN c.gross_poisha - c.commission_poisha ELSE 0 END) AS refund_poisha,
               sum(CASE WHEN jobs.payment_status = 'paid'
                        THEN c.gross_poisha - c.commission_poisha ELSE 0 END) AS net_poisha,
               count(*) AS paid_completed_jobs
        FROM ({_job_rows(filters)}) AS jobs
        JOIN provider_earning_categories c USING (booking_id)
        {category_condition}
        GROUP BY c.category_id ORDER BY net_poisha DESC, c.category_id
        LIMIT :limit
    """), {**_params(provider_id, filters), "limit": limit})
    return {"currency": CURRENCY, "items": result.mappings().all()}


async def list_history(db: AsyncSession, provider_id: UUID, filters: EarningsFilters, page: int, limit: int):
    result = await db.execute(text(f"""
        {_job_rows(filters)}
        {HISTORY_ORDER}
        LIMIT :fetch_count OFFSET :offset
    """), {**_params(provider_id, filters), "fetch_count": limit + 1, "offset": (page - 1) * limit})
    rows = result.mappings().all()
    return {"items": rows[:limit], "page": page, "limit": limit, "has_more": len(rows) > limit}


async def get_job(db: AsyncSession, provider_id: UUID, booking_id: UUID):
    result = await db.execute(text(f"""
        SELECT jobs.*, p.platform_fee_poisha, p.tax_amount_poisha,
               p.total_amount_poisha AS customer_total_paid_poisha,
               COALESCE(categories.items, '[]'::jsonb) AS categories
        FROM ({_job_rows(EarningsFilters())} AND e.booking_id = :booking_id) AS jobs
        JOIN payments p ON p.id = jobs.payment_id
        CROSS JOIN LATERAL (
            SELECT jsonb_agg(to_jsonb(details) ORDER BY details.category_name, details.category_id) AS items
            FROM (
                SELECT c.category_id, c.category_name, c.gross_poisha, c.commission_poisha,
                       CASE WHEN jobs.payment_status = 'refunded'
                            THEN c.gross_poisha - c.commission_poisha ELSE 0 END AS refund_poisha,
                       CASE WHEN jobs.payment_status = 'paid'
                            THEN c.gross_poisha - c.commission_poisha ELSE 0 END AS net_poisha
                FROM provider_earning_categories c WHERE c.booking_id = jobs.booking_id
            ) AS details
        ) AS categories
    """), {"provider_id": provider_id, "booking_id": booking_id})
    job = result.mappings().one_or_none()
    if job is None:
        raise HTTPException(404, "Earnings record not found.")
    return job


async def stream_csv(db: AsyncSession, provider_id: UUID, filters: EarningsFilters):
    result = await db.stream(text(f"""
        {_job_rows(filters)}
        {HISTORY_ORDER}
    """), _params(provider_id, filters))
    columns = tuple(EarningsJob.model_fields)
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)

    try:
        writer.writerow(columns)
        yield buffer.getvalue()
        async for rows in result.mappings().partitions(500):
            buffer.seek(0)
            buffer.truncate()
            writer.writerows(tuple(row[column] for column in columns) for row in rows)
            yield buffer.getvalue()
    finally:
        await result.close()
