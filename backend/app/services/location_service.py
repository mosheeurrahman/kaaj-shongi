from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.service_area import in_bangladesh
from app.schemas.location_schema import LocationUpdateRequest


def _table(user):
    if user["role"] == "provider":
        return "providers"
    if user["role"] == "customer":
        return "customers"
    raise HTTPException(403, "Only customers and providers can manage their location.")


async def get_my_location(db: AsyncSession, current_user: dict):
    result = await db.execute(text(f"""
        SELECT address, latitude, longitude FROM {_table(current_user)}
        WHERE id = :id AND latitude IS NOT NULL AND longitude IS NOT NULL
    """), {"id": current_user["user_id"]})
    saved = result.mappings().first()
    if saved and in_bangladesh(saved["latitude"], saved["longitude"]):
        return saved


async def update_my_location(
    db: AsyncSession,
    current_user: dict,
    location_data: LocationUpdateRequest,
):
    table_name = _table(current_user)
    user_id = current_user["user_id"]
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
            {**location_data.model_dump(), "user_id": user_id},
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
