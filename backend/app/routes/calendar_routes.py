from uuid import UUID
from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import calendar_controller as controller
from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.calendar_schema import (
    CalendarAppointmentsResponse,
    CalendarBulkSyncResponse,
    CalendarStatusResponse,
    CalendarSyncBookingResponse,
    GoogleConnectUrlResponse,
    GoogleDisconnectResponse,
)

router = APIRouter(
    prefix="/api/calendar",
    tags=["Calendar Synchronization"],
)


@router.get("/status", response_model=CalendarStatusResponse)
async def calendar_status(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.get_status(current_user, db)


@router.get("/google/connect-url", response_model=GoogleConnectUrlResponse)
async def google_connect_url(
    current_user: dict = Depends(get_current_user),
):
    return controller.get_google_connect_url(current_user)


@router.get("/google/callback")
async def google_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    redirect_url = await controller.google_oauth_callback(code, state, error, db)
    return RedirectResponse(url=redirect_url, status_code=302)


@router.post("/google/disconnect", response_model=GoogleDisconnectResponse)
async def google_disconnect(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.disconnect_google(current_user, db)


# -- calendar: Returns appointments filtered by month and include_past flag
@router.get("/appointments", response_model=CalendarAppointmentsResponse)
async def personal_appointments(
    month: str | None = Query(default=None, description="Filter by YYYY-MM"),
    include_past: bool = Query(default=False, description="Include past appointments"),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.list_appointments(current_user, db, month=month, include_past=include_past)


@router.post("/sync/{booking_id}", response_model=CalendarSyncBookingResponse)
async def sync_single_booking(
    booking_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.sync_booking(booking_id, current_user, db)


@router.post("/sync-all", response_model=CalendarBulkSyncResponse)
async def sync_all_bookings(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.sync_all(current_user, db)
