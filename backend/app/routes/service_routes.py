from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.core.dependencies import get_current_user

from app.schemas.service_schema import (
    ServiceCreate,
    ServiceUpdate,
    ServiceResponse,
)

from app.controllers.service_controller import (
    create_service,
    list_services,
    get_service,
    get_service_details,
    update_service,
    delete_service,
)


router = APIRouter(
    prefix="/api/services",
    tags=["Services"],
)


@router.post(
    "",
    response_model=ServiceResponse,
    status_code=201,
)
async def create_new_service(
    data: ServiceCreate,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await create_service(data, current_user, db)


@router.get(
    "",
    response_model=list[ServiceResponse],
)
async def get_all_services(
    db: AsyncSession = Depends(get_db),
):
    return await list_services(db)


@router.get("/{service_id}")
async def get_service_details_endpoint(
    service_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    service = await get_service_details(db, service_id)

    if service is None:
        from fastapi import HTTPException
        raise HTTPException(404, "Service not found")

    return service


@router.put(
    "/{service_id}",
    response_model=ServiceResponse,
)
async def update_existing_service(
    service_id: UUID,
    data: ServiceUpdate,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await update_service(
        service_id,
        data,
        current_user,
        db,
    )


@router.delete("/{service_id}")
async def remove_service(
    service_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await delete_service(
        service_id,
        current_user,
        db,
    )