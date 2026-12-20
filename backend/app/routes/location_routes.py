from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import location_controller
from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.location_schema import LocationUpdateRequest


router = APIRouter(prefix="/api/location", tags=["Location"])


@router.get("/me")
async def read_my_location(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await location_controller.get_customer_location(db, current_user)


@router.put("/me")
async def update_my_location(
    location_data: LocationUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await location_controller.update_my_location(
        db,
        current_user,
        location_data,
    )