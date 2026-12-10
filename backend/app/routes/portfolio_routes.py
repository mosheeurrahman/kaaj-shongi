
from uuid import UUID

from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.core.dependencies import get_current_user

from app.controllers.portfolio_controller import (
    add_portfolio,
    get_portfolio,
    delete_portfolio,
)


router = APIRouter(
    prefix="/api/services",
    tags=["Portfolio"],
)


@router.post("/{service_id}/portfolio", status_code=201)
async def create_portfolio(
    request: Request,
    service_id: UUID,
    files: list[UploadFile] = File(...),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await add_portfolio(
        request, service_id, files, current_user, db
    )


@router.get("/{service_id}/portfolio")
async def read_portfolio(
    request: Request,
    service_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    return await get_portfolio(request, service_id, db)


@router.delete("/{service_id}/portfolio/{portfolio_id}")
async def remove_portfolio(
    request: Request,
    service_id: UUID,
    portfolio_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await delete_portfolio(
        request, service_id, portfolio_id, current_user, db
    )
