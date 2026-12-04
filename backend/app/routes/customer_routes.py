from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.core.booking_pricing import booking_totals
from app.core.dependencies import get_current_user

router = APIRouter(prefix="/api/customers", tags=["Customers"])


@router.get("/me/bookings")
async def get_customer_bookings(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user)):
    if current_user["role"] != "customer":
        raise HTTPException(403, "Only customers can view their bookings")

    result = await db.execute(
        text("""
            SELECT b.booking_id, b.provider_id, p.name AS provider_name,
                   b.appointment_at, b.service_address, b.platform_fee,
                   b.tax_amount, b.status, b.created_at,
                   bi.service_id, s.service_name, bi.agreed_price,
                   bi.problem_description, bi.attachment_paths
            FROM bookings b
            JOIN providers p ON b.provider_id = p.id
            LEFT JOIN booking_items bi ON b.booking_id = bi.booking_id
            LEFT JOIN services s ON bi.service_id = s.service_id
            WHERE b.customer_id = :customer_id
            ORDER BY b.created_at DESC, bi.id
        """),
        {"customer_id": current_user["user_id"]}
    )

    rows = result.mappings().all()
    bookings = {}

    for row in rows:
        booking_id = row["booking_id"]

        if booking_id not in bookings:
            bookings[booking_id] = {
                "booking_id": booking_id,
                "provider_id": row["provider_id"],
                "provider_name": row["provider_name"],
                "appointment_at": row["appointment_at"],
                "service_address": row["service_address"],
                "platform_fee": row["platform_fee"],
                "tax_amount": row["tax_amount"],
                "status": row["status"],
                "created_at": row["created_at"],
                "subtotal": Decimal("0.00"),
                "services": []
            }

        if row["service_id"] is not None:
            price = Decimal(str(row["agreed_price"]))
            bookings[booking_id]["subtotal"] += price
            bookings[booking_id]["services"].append({
                "service_id": row["service_id"],
                "service_name": row["service_name"],
                "agreed_price": price,
                "problem_description": row["problem_description"],
                "attachment_paths": row["attachment_paths"]
            })

    for booking in bookings.values():
        booking.update(booking_totals(
            booking["subtotal"], booking["platform_fee"], booking["tax_amount"]
        ))

    return {
        "customer_id": current_user["user_id"],
        "bookings": list(bookings.values())
    }
