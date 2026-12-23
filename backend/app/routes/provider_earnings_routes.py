from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.provider_earnings_schema import (
    EarningsCategories,
    EarningsCategoriesQuery,
    EarningsFilters,
    EarningsHistory,
    EarningsHistoryQuery,
    EarningsJobDetail,
    EarningsSeries,
    EarningsSeriesQuery,
    EarningsSummary,
)
from app.controllers import provider_earnings_controller as controller


router = APIRouter(prefix="/api/provider/earnings", tags=["Provider Earnings"])


async def require_provider_id(current_user: dict = Depends(get_current_user)) -> UUID:
    if current_user["role"] != "provider":
        raise HTTPException(403, "Only providers can view earnings.")
    return current_user["user_id"]


ProviderId = Annotated[UUID, Depends(require_provider_id)]
DatabaseSession = Annotated[AsyncSession, Depends(get_db)]
Filters = Annotated[EarningsFilters, Query()]


@router.get("/summary", response_model=EarningsSummary)
async def get_summary(provider_id: ProviderId, db: DatabaseSession, filters: Filters):
    return await controller.get_summary(provider_id, db, filters)


@router.get("/series", response_model=EarningsSeries)
async def get_series(provider_id: ProviderId, db: DatabaseSession, query: Annotated[EarningsSeriesQuery, Query()]):
    return await controller.get_series(provider_id, db, query)


@router.get("/categories", response_model=EarningsCategories)
async def get_categories(
    provider_id: ProviderId, db: DatabaseSession, query: Annotated[EarningsCategoriesQuery, Query()],
):
    return await controller.get_categories(provider_id, db, query)


@router.get("/history", response_model=EarningsHistory)
async def list_history(
    provider_id: ProviderId, db: DatabaseSession, query: Annotated[EarningsHistoryQuery, Query()],
):
    return await controller.list_history(provider_id, db, query)


@router.get("/jobs/{booking_id}", response_model=EarningsJobDetail)
async def get_job(booking_id: UUID, provider_id: ProviderId, db: DatabaseSession):
    return await controller.get_job(booking_id, provider_id, db)


@router.get("/export", response_class=StreamingResponse)
async def export_csv(provider_id: ProviderId, db: DatabaseSession, filters: Filters):
    return await controller.export_csv(provider_id, db, filters)
