from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import location_controller
from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.location_schema import AddressSearch, Coordinates, LocationUpdateRequest
from app.services.geocoding_service import limit_lookups


router = APIRouter(prefix="/api/location", tags=["Location"])


@router.get("/me")
async def read_my_location(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await location_controller.get_my_location(db, current_user)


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


async def lookup_limit(request: Request):
    limit_lookups(request.client.host if request.client else "unknown")


@router.post("/search", response_model=list[LocationUpdateRequest], dependencies=[Depends(lookup_limit)])
async def search_addresses(data: AddressSearch):
    return await location_controller.search_addresses(data)


@router.post("/reverse", dependencies=[Depends(lookup_limit)])
async def reverse_address(point: Coordinates):
    return await location_controller.reverse_address(point)
