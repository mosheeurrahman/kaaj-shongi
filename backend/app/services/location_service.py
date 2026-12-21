from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.location_schema import LocationUpdateRequest
from app.services import marketplace_service
from app.services.geocoding_service import geocode_address


async def get_customer_location(db: AsyncSession, current_user: dict):
    if current_user["role"] != "customer":
        raise HTTPException(403, "Customer location requires a customer account.")
    return await marketplace_service.customer_location(db, current_user["user_id"])


async def update_my_location(
    db: AsyncSession,
    current_user: dict,
    location_data: LocationUpdateRequest,
):
    """
    Geocode an address and save the coordinates
    for the currently authenticated customer or provider.
    """

    role = current_user["role"]
    user_id = current_user["user_id"]

    # Select the correct table based on the authenticated user's role.
    if role == "provider":
        table_name = "providers"
    elif role == "customer":
        table_name = "customers"
    else:
        raise HTTPException(
            status_code=403,
            detail="Only customers and providers can update locations.",
        )

    # Convert the address into geographic coordinates.
    location = await geocode_address(location_data.address)

    query = text(f"""
        UPDATE {table_name}
        SET address = :address,
            latitude = :latitude,
            longitude = :longitude
        WHERE id = :user_id
        RETURNING address, latitude, longitude
    """)

    try:
        result = await db.execute(
            query,
            {
                "address": location["formatted_address"],
                "latitude": location["latitude"],
                "longitude": location["longitude"],
                "user_id": user_id,
            },
        )

        updated_location = result.mappings().first()

        if not updated_location:
            await db.rollback()
            raise HTTPException(
                status_code=404,
                detail="User account not found.",
            )

        await db.commit()

        return dict(updated_location)

    except Exception:
        await db.rollback()
        raise
