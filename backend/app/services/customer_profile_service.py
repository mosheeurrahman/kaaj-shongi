from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.customer_profile_schema import CustomerProfileUpdate

FIELDS = "id, name, email, phone_no, address, latitude, longitude, created_at"


async def customer_profile(db: AsyncSession, user: dict, changes: CustomerProfileUpdate | None = None):
    if user["role"] != "customer":
        raise HTTPException(403, "A customer account is required.")
    params = {"id": user["user_id"]}
    if changes is None:
        query = f"SELECT {FIELDS} FROM customers WHERE id = :id"
    else:
        params.update(changes.model_dump())
        query = f"""
            UPDATE customers SET name = :name, phone_no = :phone_no,
                address = COALESCE(:address, address),
                latitude = COALESCE(:latitude, latitude),
                longitude = COALESCE(:longitude, longitude)
            WHERE id = :id RETURNING {FIELDS}
        """
    async with db.begin():
        result = await db.execute(text(query), params)
        profile = result.mappings().one_or_none()
        if profile is None:
            raise HTTPException(404, "Customer account not found.")
        return dict(profile)
