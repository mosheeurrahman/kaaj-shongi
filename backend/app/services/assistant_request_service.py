from datetime import timedelta
from math import ceil
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


REQUEST_LIMIT = 10
REQUEST_WINDOW = timedelta(minutes=1)


async def reserve_model_request(db: AsyncSession, customer_id: UUID, session_id: UUID) -> UUID:
    request_id = uuid4()
    # The caller locked this conversation. An expired reservation can be replaced after a crash.
    result = await db.execute(text("""
        INSERT INTO ai_session_requests (session_id, request_id, expires_at)
        VALUES (:session_id, :request_id, clock_timestamp() + INTERVAL '1 minute')
        ON CONFLICT (session_id) DO UPDATE
        SET request_id = EXCLUDED.request_id, expires_at = EXCLUDED.expires_at
        WHERE ai_session_requests.expires_at <= clock_timestamp()
        RETURNING request_id
    """), {"request_id": request_id, "session_id": session_id})
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=409, detail={
            "code": "reply_pending",
            "message": "This conversation is waiting for a reply. Try again in a moment.",
        })

    await record_customer_request(db, customer_id)
    return request_id


async def record_customer_request(db: AsyncSession, customer_id: UUID) -> None:
    params = {"customer_id": customer_id}
    await db.execute(text("""
        INSERT INTO ai_customer_request_limits (customer_id)
        VALUES (:customer_id)
        ON CONFLICT (customer_id) DO NOTHING
    """), params)
    # A single row lock enforces the limit across all of the customer's conversations and workers.
    result = await db.execute(text("""
        SELECT request_times FROM ai_customer_request_limits
        WHERE customer_id = :customer_id
        FOR UPDATE
    """), params)
    saved_request_times = result.scalar_one()
    clock = await db.execute(text("SELECT clock_timestamp()"))
    current_time = clock.scalar_one()
    window_start = current_time - REQUEST_WINDOW

    recent_request_times = []
    for request_time in saved_request_times:
        if request_time > window_start:
            recent_request_times.append(request_time)

    if len(recent_request_times) >= REQUEST_LIMIT:
        retry_seconds = ceil((min(recent_request_times) - window_start).total_seconds())
        raise HTTPException(
            status_code=429,
            detail=f"You can send {REQUEST_LIMIT} messages per minute. Try again in {retry_seconds} seconds.",
            headers={"Retry-After": str(retry_seconds)},
        )

    recent_request_times.append(current_time)
    await db.execute(text("""
        UPDATE ai_customer_request_limits
        SET request_times = CAST(:request_times AS timestamptz[])
        WHERE customer_id = :customer_id
    """), {"customer_id": customer_id, "request_times": recent_request_times})


async def release_model_request(db: AsyncSession, session_id: UUID, request_id: UUID) -> bool:
    # A late worker must never clear a newer worker's reservation.
    result = await db.execute(text("""
        DELETE FROM ai_session_requests
        WHERE session_id = :session_id AND request_id = :request_id
        RETURNING request_id
    """), {"session_id": session_id, "request_id": request_id})
    return result.scalar_one_or_none() is not None
