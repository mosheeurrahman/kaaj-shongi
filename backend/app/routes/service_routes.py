from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.controllers import service_controller
from app.core.dependencies import get_current_user

router = APIRouter(prefix="/api/services", tags=["Services"])


@router.get("/{service_id}")
async def get_service( service_id: UUID,db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user)):
    service = await service_controller.get_service_details(db, service_id)

    if service is None:
        raise HTTPException(404, "Service not found")

    return dict(service)