from decimal import Decimal
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.core.dependencies import get_current_user
from uuid import uuid4
from fastapi import Request, UploadFile, File, Form

router = APIRouter(prefix="/api/bookings", tags=["Bookings"])


class BookingEstimateRequest(BaseModel):
    booking_id: UUID

class BookingServiceInput(BaseModel):
    service_id: UUID
    problem_description: str


class CreateBookingRequest(BaseModel):
    appointment_at: datetime
    service_address: str
    services: list[BookingServiceInput] = Field(min_length=1)

class BookingProblemUpdate(BaseModel):
    service_id: UUID
    problem_description: str


class UpdateBookingRequest(BaseModel):
    appointment_at: datetime | None = None
    service_address: str | None = None
    problem_descriptions: list[BookingProblemUpdate] = Field(default_factory=list)



@router.post("/estimate")
async def estimate_booking(
    request: BookingEstimateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user)):

    if current_user["role"] != "customer":
        raise HTTPException(403, "Only customers can estimate their bookings")

    booking_result = await db.execute(
        text("""
            SELECT booking_id, platform_fee, tax_amount
            FROM bookings
            WHERE booking_id = :booking_id
              AND customer_id = :customer_id
        """),
        {
            "booking_id": request.booking_id,
            "customer_id": current_user["user_id"]
        }
    )

    booking = booking_result.mappings().one_or_none()

    if booking is None:
        raise HTTPException(404, "Booking not found")

    items_result = await db.execute(
        text("""
            SELECT bi.service_id, s.service_name, bi.agreed_price
            FROM booking_items bi
            JOIN services s ON bi.service_id = s.service_id
            WHERE bi.booking_id = :booking_id
        """),
        {"booking_id": request.booking_id}
    )

    items = items_result.mappings().all()

    if not items:
        raise HTTPException(400, "No services found in this booking")

    services = []
    subtotal = Decimal("0.00")

    for item in items:
        price = Decimal(str(item["agreed_price"]))
        subtotal += price
        services.append({
            "service_id": item["service_id"],
            "service_name": item["service_name"],
            "agreed_price": price
        })

    platform_fee = Decimal(str(booking["platform_fee"]))
    tax_amount = Decimal(str(booking["tax_amount"]))
    total_amount = subtotal + platform_fee + tax_amount

    return {
        "booking_id": request.booking_id,
        "services": services,
        "subtotal": subtotal,
        "platform_fee": platform_fee,
        "tax_amount": tax_amount,
        "total_amount": total_amount
    }


@router.post("")
async def create_booking(
    request: CreateBookingRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    if current_user["role"] != "customer":
        raise HTTPException(403, "Only customers can create bookings")

    customer_id = current_user["user_id"]
    service_ids = [item.service_id for item in request.services]

    if len(service_ids) != len(set(service_ids)):
        raise HTTPException(400, "Duplicate services are not allowed")

    async with db.begin():
        result = await db.execute(
            text("""
                SELECT service_id, provider_id, service_name, price
                FROM services
                WHERE service_id = ANY(:ids) AND active = TRUE
            """),
            {"ids": service_ids}
        )
        services = result.mappings().all()

        if len(services) != len(service_ids):
            raise HTTPException(404, "One or more services were not found or are inactive")

        provider_ids = {s["provider_id"] for s in services}

        if len(provider_ids) != 1:
            raise HTTPException(400, "All services must belong to the same provider")

        provider_id = services[0]["provider_id"]
        subtotal = sum((Decimal(str(s["price"])) for s in services), Decimal("0.00"))
        platform_fee = subtotal * Decimal("0.05")
        tax_amount = subtotal * Decimal("0.10")

        result = await db.execute(
            text("""
                INSERT INTO bookings (
                    customer_id, provider_id, appointment_at,
                    service_address, platform_fee, tax_amount
                )
                VALUES (
                    :customer_id, :provider_id, :appointment_at,
                    :address, :platform_fee, :tax_amount
                )
                RETURNING booking_id
            """),
            {
                "customer_id": customer_id,
                "provider_id": provider_id,
                "appointment_at": request.appointment_at,
                "address": request.service_address,
                "platform_fee": platform_fee,
                "tax_amount": tax_amount
            }
        )
        booking_id = result.scalar_one()

        descriptions = {s.service_id: s.problem_description for s in request.services}

        for service in services:
            await db.execute(
                text("""
                    INSERT INTO booking_items (
                        booking_id, service_id, agreed_price, problem_description
                    )
                    VALUES (:booking_id, :service_id, :price, :description)
                """),
                {
                    "booking_id": booking_id,
                    "service_id": service["service_id"],
                    "price": service["price"],
                    "description": descriptions[service["service_id"]]
                }
            )

        await db.execute(
            text("""
                INSERT INTO booking_status_history (
                    booking_id, status, changed_by_customer
                )
                VALUES (:booking_id, 'pending', TRUE)
            """),
            {"booking_id": booking_id}
        )

    return {
        "message": "Booking created successfully",
        "booking_id": booking_id,
        "provider_id": provider_id,
        "services": [
            {
                "service_id": s["service_id"],
                "service_name": s["service_name"],
                "agreed_price": s["price"]
            }
            for s in services
        ],
        "subtotal": subtotal,
        "platform_fee": platform_fee,
        "tax_amount": tax_amount,
        "total_amount": subtotal + platform_fee + tax_amount,
        "status": "pending"
    }


@router.get("/{booking_id}")
async def get_booking_details(booking_id: UUID,db: AsyncSession = Depends(get_db),
                              current_user: dict = Depends(get_current_user)):
    
    if current_user["role"] not in ("customer", "provider"):
        raise HTTPException(403, "Access denied")

    result = await db.execute(
        text("""
            SELECT b.booking_id, b.customer_id, c.name AS customer_name,
                   b.provider_id, p.name AS provider_name, b.appointment_at,
                   b.service_address, b.platform_fee, b.tax_amount,
                   b.status, b.created_at
            FROM bookings b
            JOIN customers c ON b.customer_id = c.id
            JOIN providers p ON b.provider_id = p.id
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
            "role": current_user["role"]
        }
    )

    booking = result.mappings().one_or_none()

    if booking is None:
        raise HTTPException(404, "Booking not found")

    result = await db.execute(
        text("""
            SELECT bi.service_id, s.service_name, bi.agreed_price,
                   bi.problem_description, bi.attachment_paths
            FROM booking_items bi
            JOIN services s ON bi.service_id = s.service_id
            WHERE bi.booking_id = :booking_id
        """),
        {"booking_id": booking_id}
    )

    items = result.mappings().all()
    subtotal = sum(
        (Decimal(str(item["agreed_price"])) for item in items),
        Decimal("0.00")
    )

    result = await db.execute(
        text("""
            SELECT status, changed_by_customer, changed_at, reason
            FROM booking_status_history
            WHERE booking_id = :booking_id
            ORDER BY changed_at
        """),
        {"booking_id": booking_id}
    )

    history = result.mappings().all()

    return {
        "booking": dict(booking),
        "services": [dict(item) for item in items],
        "subtotal": subtotal,
        "platform_fee": booking["platform_fee"],
        "tax_amount": booking["tax_amount"],
        "total_amount": subtotal + booking["platform_fee"] + booking["tax_amount"],
        "status_history": [dict(entry) for entry in history]
    }



@router.patch("/{booking_id}")
async def update_booking( booking_id: UUID, request: UpdateBookingRequest,
                         db: AsyncSession = Depends(get_db),
                        current_user: dict = Depends(get_current_user)):
    
    if current_user["role"] != "customer":
        raise HTTPException(403, "Only customers can edit bookings")

    async with db.begin():
        result = await db.execute(
            text("""
                SELECT status FROM bookings
                WHERE booking_id = :id AND customer_id = :customer_id
                FOR UPDATE
            """),
            {
                "id": booking_id,
                "customer_id": current_user["user_id"]
            }
        )
        booking = result.mappings().one_or_none()

        if booking is None:
            raise HTTPException(404, "Booking not found")

        if booking["status"] != "pending":
            raise HTTPException(400, "Only pending bookings can be edited")

        if request.appointment_at is None and request.service_address is None and not request.problem_descriptions:
            raise HTTPException(400, "No changes provided")

        if request.service_address is not None and not request.service_address.strip():
            raise HTTPException(400, "Service address cannot be empty")

        service_ids = [item.service_id for item in request.problem_descriptions]

        if len(service_ids) != len(set(service_ids)):
            raise HTTPException(400, "Duplicate service IDs")

        if service_ids:
            result = await db.execute(
                text("""
                    SELECT service_id FROM booking_items
                    WHERE booking_id = :id AND service_id = ANY(:ids)
                """),
                {"id": booking_id, "ids": service_ids}
            )
            existing_ids = {row[0] for row in result.fetchall()}

            if existing_ids != set(service_ids):
                raise HTTPException(400, "Some services do not belong to this booking")

            for item in request.problem_descriptions:
                if not item.problem_description.strip():
                    raise HTTPException(400, "Problem description cannot be empty")

                await db.execute(
                    text("""
                        UPDATE booking_items
                        SET problem_description = :description
                        WHERE booking_id = :booking_id AND service_id = :service_id
                    """),
                    {
                        "description": item.problem_description,
                        "booking_id": booking_id,
                        "service_id": item.service_id
                    }
                )
        if request.appointment_at is not None:
             await db.execute(
          text("""
            UPDATE bookings
            SET appointment_at = :appointment_at
            WHERE booking_id = :booking_id
             """),
                {"appointment_at": request.appointment_at, "booking_id": booking_id}
                     )

        if request.service_address is not None:
             await db.execute(
                     text("""
                            UPDATE bookings
                            SET service_address = :address
                            WHERE booking_id = :booking_id
                     """),
                 {"address": request.service_address, "booking_id": booking_id} )

        result = await db.execute(
            text("""
                SELECT booking_id, appointment_at, service_address, status
                FROM bookings
                WHERE booking_id = :id
            """),
            {"id": booking_id}
        )
        updated_booking = result.mappings().one()

    return {
        "message": "Booking updated successfully",
        **dict(updated_booking)
    }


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

            booking_item_id = result.scalar_one_or_none()

            booking_item = result.mappings().one_or_none()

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