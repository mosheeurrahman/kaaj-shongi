from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import scheduling_controller
from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.booking_schedule_schema import CalendarDate, ProviderAvailability


router = APIRouter(prefix="/api/providers", tags=["Provider Scheduling"])


@router.get("/{provider_id}/availability", response_model=ProviderAvailability)
async def get_provider_availability(
    provider_id: UUID,
    day: Annotated[CalendarDate, Query(alias="date")],
    exclude_booking_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await scheduling_controller.customer_availability(db, current_user, provider_id, day, exclude_booking_id)
