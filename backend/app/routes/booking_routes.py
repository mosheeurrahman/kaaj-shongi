from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from sqlalchemy import text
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
    if current_user["role"] not in ("customer", "provider"):
        raise HTTPException(403, "Access denied")

    result = await db.execute(
        text("""
            SELECT bi.service_id, s.service_name, bi.attachment_paths
            FROM bookings b
            JOIN booking_items bi ON b.booking_id = bi.booking_id
            JOIN services s ON bi.service_id = s.service_id
            WHERE b.booking_id = :booking_id
              AND (
                  (CAST(:role AS TEXT) = 'customer' AND b.customer_id = :user_id)
                  OR
                  (CAST(:role AS TEXT) = 'provider' AND b.provider_id = :user_id)
              )
        """),
        {
            "booking_id": booking_id,
            "user_id": current_user["user_id"],
            "role": current_user["role"],
        },
    )

    items = result.mappings().all()

    if not items:
        raise HTTPException(404, "Booking not found")

    supabase = request.app.state.supabase
    bucket = supabase.storage.from_("problem_image")

    services = []

    for item in items:
        images = []

        for path in item["attachment_paths"] or []:
            signed = await bucket.create_signed_url(path, 3600)

            images.append({
                "path": path,
                "url": signed["signedURL"],
            })

        services.append({
            "service_id": item["service_id"],
            "service_name": item["service_name"],
            "images": images,
        })

    return {"services": services}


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
    
    if current_user["role"] != "customer":
        raise HTTPException(403, "Only customers can upload problem images")

    if not 1 <= len(files) <= 5:
        raise HTTPException(400, "Upload minimum 1 and maximum 5 images")

    max_size = 5 * 1024 * 1024
    validated_files = []

    for file in files:
        content = await file.read(max_size + 1)

        if not content or len(content) > max_size:
            raise HTTPException(400, "Each image must be under 5 MB")

        if content.startswith(b"\xff\xd8\xff"):
            content_type, extension = "image/jpeg", "jpg"
        elif content.startswith(b"\x89PNG\r\n\x1a\n"):
            content_type, extension = "image/png", "png"
        elif content[:4] == b"RIFF" and content[8:12] == b"WEBP":
            content_type, extension = "image/webp", "webp"
        else:
            raise HTTPException(400, "Only valid JPEG, PNG and WebP images are allowed")

        if file.content_type != content_type:
            raise HTTPException(400, "Image content does not match its file type")

        validated_files.append((content, content_type, extension))

    supabase = request.app.state.supabase
    bucket = supabase.storage.from_("problem_image")
    uploaded_paths = []

    try:
        async with db.begin():
            result = await db.execute(
                text("""
                   SELECT bi.id, b.status
                    FROM bookings b
                    JOIN booking_items bi ON b.booking_id = bi.booking_id
                    WHERE b.booking_id = :booking_id
                        AND b.customer_id = :customer_id
                        AND bi.service_id = :service_id
                            FOR UPDATE OF b, bi
                """),
                {
                    "booking_id": booking_id,
                    "customer_id": current_user["user_id"],
                    "service_id": service_id
                }
            )

            booking_item = result.mappings().one_or_none()

            if booking_item is None:
                  raise HTTPException(404, "Booking or service not found")

            if booking_item["status"] != "pending":
                     raise HTTPException(409, "Images can only be uploaded to pending bookings")

            booking_item_id = booking_item["id"]

            if booking_item is None:
                 raise HTTPException(404, "Booking or service not found")

            if booking_item["status"] != "pending":
                 raise HTTPException(409, "Images can only be uploaded to pending bookings")

            booking_item_id = booking_item["id"]

            for content, content_type, extension in validated_files:
                path = f"{booking_id}/{service_id}/{uuid4().hex}.{extension}"

                await bucket.upload(
                    path,
                    content,
                    {
                        "content-type": content_type,
                        "upsert": "false"
                    }
                )

                uploaded_paths.append(path)

            for path in uploaded_paths:
                await db.execute(
                    text("""
                        UPDATE booking_items
                        SET attachment_paths = array_append(attachment_paths, :path)
                        WHERE id = :item_id
                    """),
                    {
                        "path": path,
                        "item_id": booking_item_id
                    }
                )

    except Exception:
        if uploaded_paths:
            try:
                await bucket.remove(uploaded_paths)
            except Exception:
                import logging
                logging.exception("Failed to clean up uploaded images")

        raise

    return {
        "message": "Problem images uploaded successfully",
        "booking_id": booking_id,
        "service_id": service_id,
        "attachment_paths": uploaded_paths
    }
