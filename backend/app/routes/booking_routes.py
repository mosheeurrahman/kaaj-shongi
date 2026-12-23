from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import booking_controller as controller
from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.booking_request_schema import BookingConflict
from app.schemas.booking_schema import BookingEstimateRequest, BookingQuoteRequest, CreateBookingRequest, UpdateBookingRequest


router = APIRouter(prefix="/api/bookings", tags=["Bookings"])
SCHEDULE_CONFLICT = {409: {"model": BookingConflict, "description": "Booking conflict or unavailable slots"}}


@router.post("/quote")
async def create_booking_quote(
    request: BookingQuoteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await controller.create_booking_quote(request, db, current_user)


@router.post("/estimate")
async def estimate_booking(
    request: BookingEstimateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await controller.estimate_booking(request, db, current_user)


@router.post("", responses=SCHEDULE_CONFLICT)
async def create_booking(
    request: CreateBookingRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await controller.create_booking(request, idempotency_key, db, current_user)


@router.get("/{booking_id}")
async def get_booking_details(
    booking_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await controller.get_booking_details(booking_id, db, current_user)


@router.get("/{booking_id}/attachments")
async def get_booking_attachments(
    request: Request,
    booking_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await controller.get_booking_attachments(request, booking_id, db, current_user)


@router.patch("/{booking_id}", responses=SCHEDULE_CONFLICT)
async def update_booking(
    booking_id: UUID,
    request: UpdateBookingRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await controller.update_booking(booking_id, request, db, current_user)


@router.post("/{booking_id}/attachments")
async def add_booking_attachments(request: Request, booking_id: UUID,
                                  service_id: UUID = Form(...),
                                  files: list[UploadFile] = File(...),
                                  db: AsyncSession = Depends(get_db),
                                  current_user: dict = Depends(get_current_user)):
    return await controller.add_booking_attachments(request, booking_id, service_id, files, db, current_user)
