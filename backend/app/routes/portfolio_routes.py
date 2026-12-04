from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.core.dependencies import get_current_user

from app.schemas.portfolio_schema import (
    PortfolioCreate,
    PortfolioResponse,
)

from app.controllers.portfolio_controller import (
    add_portfolio,
    get_portfolio,
    delete_portfolio,
    replace_portfolio,
)


router = APIRouter(
    prefix="/api/services",
    tags=["Portfolio"],
)


@router.post("/{service_id}/portfolio", response_model=PortfolioResponse, status_code=201)
async def create_portfolio(
    service_id: UUID,
    data: PortfolioCreate,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await add_portfolio(service_id, data, current_user, db)


@router.get("/{service_id}/portfolio", response_model=PortfolioResponse)
async def read_portfolio(
    service_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    return await get_portfolio(service_id, db)


@router.put("/{service_id}/portfolio", response_model=PortfolioResponse)
async def update_portfolio(
    service_id: UUID,
    data: PortfolioCreate,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await replace_portfolio(service_id, data, current_user, db)


@router.delete("/{service_id}/portfolio")
async def remove_portfolio(
    service_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await delete_portfolio(service_id, current_user, db)
