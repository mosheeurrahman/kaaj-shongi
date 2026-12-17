
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.core.dependencies import get_current_user

from app.controllers.provider_service_controller import (
    get_provider_service_dashboard,
    get_provider_service_details,
    reactivate_provider_service,
)


router = APIRouter(
    prefix="/api/provider/services",
    tags=["Provider Services"],
)


@router.get("/dashboard")
async def get_my_service_dashboard(
    request: Request,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await get_provider_service_dashboard(
        request,
        current_user,
        db,
    )


@router.get("/{service_id}")
async def get_my_service_details(
    request: Request,
    service_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await get_provider_service_details(
        request,
        service_id,
        current_user,
        db,
    )


@router.patch("/{service_id}/reactivate")
async def reactivate_my_service(
    service_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await reactivate_provider_service(
        service_id,
        current_user,
        db,
    )
