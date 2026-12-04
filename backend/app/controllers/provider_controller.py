from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.provider_schema import ProviderProfileUpdate


async def update_provider_profile(
    db: AsyncSession, provider_id: UUID, data: ProviderProfileUpdate
) -> dict:
    changes = data.model_dump(exclude_unset=True)
    assignments = ", ".join(f"{field} = :{field}" for field in changes)
    async with db.begin():
        result = await db.execute(
            text(f"""
                UPDATE providers
                SET {assignments}
                WHERE id = :provider_id
                RETURNING id, name, email, phone_no, address, bio, profile_pic_path, created_at
            """),
            {**changes, "provider_id": provider_id},
        )
        profile = result.mappings().one_or_none()
        if profile is None:
            raise HTTPException(404, "Provider not found")
    return dict(profile)
