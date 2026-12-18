from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection

from app.database import engine
from app.services import payment_service


async def verify_service_payment(booking_id: UUID, connection: AsyncConnection | None = None) -> bool | None:
    """Check the local payment record. Return None if the database read fails."""
    try:
        if connection is not None:
            return await read_verified_payment(connection, booking_id)
        async with engine.connect() as reader:
            return await read_verified_payment(reader, booking_id)
    except SQLAlchemyError:
        return None


async def read_verified_payment(connection: AsyncConnection, booking_id: UUID) -> bool:
    customer_id = await connection.scalar(text("""
        SELECT bookings.customer_id FROM bookings
        JOIN payments ON payments.booking_id = bookings.booking_id
        JOIN transactions ON transactions.payment_id = payments.id
        WHERE bookings.booking_id = :booking_id AND payments.status = 'paid'
          AND transactions.kind = 'checkout' AND transactions.status = 'succeeded'
          AND transactions.stripe_checkout_session_id IS NOT NULL
          AND transactions.stripe_payment_intent_id IS NOT NULL
          AND transactions.amount_poisha = payments.total_amount_poisha
          AND transactions.currency = payments.currency
          AND transactions.last_error_code IS NULL
          AND EXISTS (
              SELECT 1 FROM payment_status_history
              WHERE payment_id = payments.id AND new_status = 'paid'
                AND source = 'stripe' AND stripe_event_id IS NOT NULL
          )
    """), {"booking_id": booking_id})
    if customer_id is None:
        return False

    booking = await payment_service.load_checkout_booking(connection, booking_id, customer_id)
    if booking["payment_status"] != "paid" or not payment_service.booking_ready_for_payment(booking):
        return False
    summary = payment_service.build_checkout_summary(booking)
    return payment_service.checkout_price_matches(booking, summary)
