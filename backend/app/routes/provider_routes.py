from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers.provider_controller import update_provider_profile
from app.controllers.service_controller import list_provider_services
from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.provider_schema import ProviderOwnProfile, ProviderProfileUpdate
from app.schemas.service_schema import ServiceResponse


router = APIRouter(prefix="/api/providers", tags=["Providers"])


async def require_provider(current_user: dict = Depends(get_current_user)) -> UUID:
    if current_user["role"] != "provider":
        raise HTTPException(403, "Only providers can manage their profile and services")
    return current_user["user_id"]


@router.get("/me/services", response_model=list[ServiceResponse])
async def get_my_services(
    active: bool | None = None,
    provider_id: UUID = Depends(require_provider),
    db: AsyncSession = Depends(get_db),
):
    return await list_provider_services(db, provider_id, active)


@router.patch("/me", response_model=ProviderOwnProfile)
async def update_my_profile(
    data: ProviderProfileUpdate,
    provider_id: UUID = Depends(require_provider),
    db: AsyncSession = Depends(get_db),
):
    return await update_provider_profile(db, provider_id, data)
