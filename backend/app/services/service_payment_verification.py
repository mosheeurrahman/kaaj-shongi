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
        SELECT b.customer_id FROM confirmed_booking_finances f
        JOIN bookings b ON b.booking_id=f.booking_id
        JOIN payments p ON p.id=f.payment_id
        WHERE f.booking_id=:booking_id AND p.status='paid'
    """), {"booking_id": booking_id})
    if customer_id is None:
        return False

    booking = await payment_service.load_checkout_booking(connection, booking_id, customer_id)
    if booking["payment_status"] != "paid":
        return False
    summary = payment_service.build_checkout_summary(booking)
    return payment_service.checkout_price_matches(booking, summary)
