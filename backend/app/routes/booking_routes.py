from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.core.dependencies import get_current_user
from uuid import uuid4
from fastapi import Request, UploadFile, File, Form
from app.core.security import create_booking_quote_token, decode_booking_quote_token
import jwt
import hashlib
import json
from fastapi.encoders import jsonable_encoder

router = APIRouter(prefix="/api/bookings", tags=["Bookings"])


class BookingEstimateRequest(BaseModel):
    booking_id: UUID

class BookingQuoteRequest(BaseModel):
    service_ids: list[UUID] = Field(min_length=1)

class BookingServiceInput(BaseModel):
    service_id: UUID
    problem_description: str


class CreateBookingRequest(BaseModel):
    appointment_at: datetime
    service_address: str
    services: list[BookingServiceInput] = Field(min_length=1)
    quote_token: str

def generate_booking_fingerprint(
    request: CreateBookingRequest,
    customer_id: UUID,
    session_id: UUID,
) -> bytes:
    payload = request.model_dump(mode="json")

    payload["services"] = sorted(
        payload["services"],
        key=lambda item: item["service_id"],
    )

    fingerprint_data = {
        "customer_id": str(customer_id),
        "session_id": str(session_id),
        "request": payload,
    }

    serialized = json.dumps(
        fingerprint_data,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    return hashlib.sha256(serialized).digest()

class BookingProblemUpdate(BaseModel):
    service_id: UUID
    problem_description: str


class UpdateBookingRequest(BaseModel):
    appointment_at: datetime | None = None
    service_address: str | None = None
    problem_descriptions: list[BookingProblemUpdate] = Field(default_factory=list)

@router.post("/quote")
async def create_booking_quote(
    request: BookingQuoteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    if current_user["role"] != "customer":
        raise HTTPException(403, "Only customers can request booking quotes")

    service_ids = request.service_ids

    if len(service_ids) != len(set(service_ids)):
        raise HTTPException(400, "Duplicate services are not allowed")

    result = await db.execute(
        text("""
            SELECT service_id, provider_id, service_name, price
            FROM services
            WHERE service_id = ANY(:ids)
              AND active = TRUE
        """),
        {"ids": service_ids},
    )

    rows = result.mappings().all()

    if len(rows) != len(service_ids):
        raise HTTPException(
            404,
            "One or more services were not found or are inactive",
        )

    services_by_id = {
        row["service_id"]: row
        for row in rows
    }

    services = [
        services_by_id[service_id]
        for service_id in service_ids
    ]

    provider_ids = {service["provider_id"] for service in services}

    if len(provider_ids) != 1:
        raise HTTPException(
            400,
            "All selected services must belong to the same provider",
        )

    provider_id = services[0]["provider_id"]

    cent = Decimal("0.01")

    quoted_services = []
    subtotal = Decimal("0.00")

    for service in services:
        price = Decimal(str(service["price"])).quantize(
            cent,
            rounding=ROUND_HALF_UP,
        )

        subtotal += price

        quoted_services.append({
            "service_id": str(service["service_id"]),
            "service_name": service["service_name"],
            "price": format(price, ".2f"),
        })

    platform_fee = (subtotal * Decimal("0.05")).quantize(
        cent,
        rounding=ROUND_HALF_UP,
    )

    tax_amount = (subtotal * Decimal("0.10")).quantize(
        cent,
        rounding=ROUND_HALF_UP,
    )

    total_amount = subtotal + platform_fee + tax_amount

    quote_claims = {
        "sub": str(current_user["user_id"]),
        "sid": str(current_user["session_id"]),
        "provider_id": str(provider_id),
        "services": quoted_services,
        "subtotal": format(subtotal, ".2f"),
        "platform_fee": format(platform_fee, ".2f"),
        "tax_amount": format(tax_amount, ".2f"),
        "total_amount": format(total_amount, ".2f"),
    }

    quote_token, expires_at = create_booking_quote_token(quote_claims)

    return {
        "quote_token": quote_token,
        "expires_at": expires_at,
        "provider_id": provider_id,
        "services": [
            {
                "service_id": UUID(service["service_id"]),
                "service_name": service["service_name"],
                "price": Decimal(service["price"]),
            }
            for service in quoted_services
        ],
        "subtotal": subtotal,
        "platform_fee": platform_fee,
        "tax_amount": tax_amount,
        "total_amount": total_amount,
    }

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
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    if current_user["role"] != "customer":
        raise HTTPException(403, "Only customers can create bookings")

    idempotency_key = idempotency_key.strip()

    if not idempotency_key:
        raise HTTPException(422, "Idempotency-Key cannot be empty")

    if not request.service_address.strip():
        raise HTTPException(422, "Service address cannot be empty")

    if request.appointment_at.tzinfo is None or request.appointment_at.utcoffset() is None:
        raise HTTPException(422, "Appointment time must include a timezone")

    service_ids = [item.service_id for item in request.services]

    if len(service_ids) != len(set(service_ids)):
        raise HTTPException(400, "Duplicate services are not allowed")

    for item in request.services:
        if not item.problem_description.strip():
            raise HTTPException(422, "Problem descriptions cannot be empty")

    customer_id = current_user["user_id"]
    session_id = current_user["session_id"]

    fingerprint = generate_booking_fingerprint(request, customer_id, session_id)

    async with db.begin():

        # 1. Reserve the idempotency key.
        result = await db.execute(
            text("""
                INSERT INTO booking_idempotency (
                    customer_id,
                    idempotency_key,
                    request_fingerprint
                )
                VALUES (
                    :customer_id,
                    :idempotency_key,
                    :fingerprint
                )
                ON CONFLICT (customer_id, idempotency_key)
                DO NOTHING
                RETURNING customer_id
            """),
            {
                "customer_id": customer_id,
                "idempotency_key": idempotency_key,
                "fingerprint": fingerprint,
            },
        )

        is_new_request = result.scalar_one_or_none() is not None

        # 2. Handle an existing request.
        if not is_new_request:
            result = await db.execute(
                text("""
                    SELECT request_fingerprint, booking_id, response_body
                    FROM booking_idempotency
                    WHERE customer_id = :customer_id
                      AND idempotency_key = :idempotency_key
                    FOR UPDATE
                """),
                {
                    "customer_id": customer_id,
                    "idempotency_key": idempotency_key,
                },
            )

            existing = result.mappings().one_or_none()

            if existing is None:
                raise HTTPException(409, "Unable to retrieve the previous booking request")

            if bytes(existing["request_fingerprint"]) != fingerprint:
                raise HTTPException(
                    409,
                    "This Idempotency-Key was already used with a different request",
                )

            if existing["booking_id"] is None or existing["response_body"] is None:
                raise HTTPException(
                    409,
                    "The previous booking request is incomplete",
                )

            return existing["response_body"]

        # 3. Validate the quotation.
        try:
            quote = decode_booking_quote_token(request.quote_token)
        except jwt.ExpiredSignatureError:
            raise HTTPException(409, "Quotation expired. Please request a new quote.")
        except jwt.InvalidTokenError:
            raise HTTPException(400, "Invalid quotation token")

        if quote.get("type") != "booking_quote":
            raise HTTPException(400, "Invalid quotation token")

        if (
            quote.get("sub") != str(customer_id)
            or quote.get("sid") != str(session_id)
        ):
            raise HTTPException(403, "Quotation does not belong to your current session")

        # 4. Extract and validate quoted prices.
        try:
            quoted_provider_id = UUID(quote["provider_id"])
            quoted_services = quote["services"]
            quoted_prices = {}

            if not isinstance(quoted_services, list) or not quoted_services:
                raise ValueError("Invalid services")

            for item in quoted_services:
                service_id = UUID(item["service_id"])
                price = Decimal(str(item["price"]))

                if not price.is_finite() or price < 0 or service_id in quoted_prices:
                    raise ValueError("Invalid quoted service")

                quoted_prices[service_id] = price

            quoted_subtotal = Decimal(str(quote["subtotal"]))
            quoted_platform_fee = Decimal(str(quote["platform_fee"]))
            quoted_tax_amount = Decimal(str(quote["tax_amount"]))
            quoted_total = Decimal(str(quote["total_amount"]))

            amounts = [
                quoted_subtotal,
                quoted_platform_fee,
                quoted_tax_amount,
                quoted_total,
            ]

            if any(not amount.is_finite() or amount < 0 for amount in amounts):
                raise ValueError("Invalid quotation amounts")

        except (KeyError, TypeError, ValueError, InvalidOperation):
            raise HTTPException(400, "Quotation contains invalid data")

        if set(quoted_prices) != set(service_ids) or len(quoted_prices) != len(service_ids):
            raise HTTPException(409, "Selected services do not match the quotation")

        # 5. Verify the quotation's financial calculations.
        cent = Decimal("0.01")

        subtotal = sum(quoted_prices.values(), Decimal("0.00")).quantize(
            cent, rounding=ROUND_HALF_UP
        )

        platform_fee = (subtotal * Decimal("0.05")).quantize(
            cent, rounding=ROUND_HALF_UP
        )

        tax_amount = (subtotal * Decimal("0.10")).quantize(
            cent, rounding=ROUND_HALF_UP
        )

        total_amount = subtotal + platform_fee + tax_amount

        if (
            subtotal != quoted_subtotal
            or platform_fee != quoted_platform_fee
            or tax_amount != quoted_tax_amount
            or total_amount != quoted_total
        ):
            raise HTTPException(400, "Quotation contains inconsistent prices")

        # 6. Lock and verify current services.
        result = await db.execute(
            text("""
                SELECT service_id, provider_id, service_name, price
                FROM services
                WHERE service_id = ANY(:ids)
                  AND active = TRUE
                FOR UPDATE
            """),
            {"ids": service_ids},
        )

        rows = result.mappings().all()

        if len(rows) != len(service_ids):
            raise HTTPException(409, "One or more services are unavailable")

        services_by_id = {row["service_id"]: row for row in rows}
        services = [services_by_id[service_id] for service_id in service_ids]

        provider_ids = {service["provider_id"] for service in services}

        if len(provider_ids) != 1 or next(iter(provider_ids)) != quoted_provider_id:
            raise HTTPException(409, "Provider does not match the quotation")

        for service in services:
            service_id = service["service_id"]
            current_price = Decimal(str(service["price"])).quantize(
                cent, rounding=ROUND_HALF_UP
            )

            if current_price != quoted_prices[service_id]:
                raise HTTPException(
                    409,
                    "Service price changed. Please request a new quotation.",
                )

        provider_id = quoted_provider_id

        if request.appointment_at <= datetime.now(timezone.utc):
            raise HTTPException(422, "Appointment time must be in the future")

        # 7. Create the booking.
        result = await db.execute(
            text("""
                INSERT INTO bookings (
                    customer_id,
                    provider_id,
                    appointment_at,
                    service_address,
                    platform_fee,
                    tax_amount
                )
                VALUES (
                    :customer_id,
                    :provider_id,
                    :appointment_at,
                    :address,
                    :platform_fee,
                    :tax_amount
                )
                RETURNING booking_id
            """),
            {
                "customer_id": customer_id,
                "provider_id": provider_id,
                "appointment_at": request.appointment_at,
                "address": request.service_address.strip(),
                "platform_fee": platform_fee,
                "tax_amount": tax_amount,
            },
        )

        booking_id = result.scalar_one()

        # 8. Save agreed prices and problem descriptions.
        descriptions = {
            item.service_id: item.problem_description.strip()
            for item in request.services
        }

        for service in services:
            service_id = service["service_id"]

            await db.execute(
                text("""
                    INSERT INTO booking_items (
                        booking_id,
                        service_id,
                        agreed_price,
                        problem_description
                    )
                    VALUES (
                        :booking_id,
                        :service_id,
                        :price,
                        :description
                    )
                """),
                {
                    "booking_id": booking_id,
                    "service_id": service_id,
                    "price": quoted_prices[service_id],
                    "description": descriptions[service_id],
                },
            )

        # 9. Record initial Pending status.
        await db.execute(
            text("""
                INSERT INTO booking_status_history (
                    booking_id,
                    status,
                    changed_by_customer
                )
                VALUES (:booking_id, 'pending', TRUE)
            """),
            {"booking_id": booking_id},
        )

        # 10. Prepare the original response.
        response_body = {
            "message": "Booking created successfully",
            "booking_id": booking_id,
            "provider_id": provider_id,
            "services": [
                {
                    "service_id": service["service_id"],
                    "service_name": service["service_name"],
                    "agreed_price": quoted_prices[service["service_id"]],
                }
                for service in services
            ],
            "subtotal": subtotal,
            "platform_fee": platform_fee,
            "tax_amount": tax_amount,
            "total_amount": total_amount,
            "status": "pending",
        }

        safe_response = jsonable_encoder(response_body)

        # 11. Save the original response for future retries.
        await db.execute(
            text("""
                UPDATE booking_idempotency
                SET booking_id = :booking_id,
                    response_body = CAST(:response_body AS JSONB)
                WHERE customer_id = :customer_id
                  AND idempotency_key = :idempotency_key
            """),
            {
                "booking_id": booking_id,
                "response_body": json.dumps(safe_response),
                "customer_id": customer_id,
                "idempotency_key": idempotency_key,
            },
        )

    return safe_response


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


@router.patch("/{booking_id}")
async def update_booking(
    booking_id: UUID,
    request: UpdateBookingRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    if current_user["role"] != "customer":
        raise HTTPException(403, "Only customers can edit bookings")

    # 1. Validate appointment time.
    appointment_at = request.appointment_at

    if appointment_at is not None:
        if appointment_at.tzinfo is None or appointment_at.utcoffset() is None:
            raise HTTPException(422, "Appointment time must include a timezone")

        if appointment_at <= datetime.now(timezone.utc):
            raise HTTPException(422, "Appointment time must be in the future")

    # 2. Normalize and validate service address.
    service_address = request.service_address

    if service_address is not None:
        service_address = service_address.strip()

        if not service_address:
            raise HTTPException(422, "Service address cannot be empty")

    # 3. Normalize and validate problem descriptions.
    problem_descriptions = {}

    for item in request.problem_descriptions:
        description = item.problem_description.strip()

        if not description:
            raise HTTPException(422, "Problem description cannot be empty")

        if item.service_id in problem_descriptions:
            raise HTTPException(400, "Duplicate service IDs")

        problem_descriptions[item.service_id] = description

    # 4. Reject requests without changes.
    if (
        appointment_at is None
        and service_address is None
        and not problem_descriptions
    ):
        raise HTTPException(400, "No changes provided")

    async with db.begin():

        # 5. Lock booking and verify ownership.
        result = await db.execute(
            text("""
                SELECT status
                FROM bookings
                WHERE booking_id = :id
                  AND customer_id = :customer_id
                FOR UPDATE
            """),
            {
                "id": booking_id,
                "customer_id": current_user["user_id"],
            },
        )

        booking = result.mappings().one_or_none()

        if booking is None:
            raise HTTPException(404, "Booking not found")

        if booking["status"] != "pending":
            raise HTTPException(400, "Only pending bookings can be edited")

        # 6. Verify that submitted services belong to this booking.
        service_ids = list(problem_descriptions.keys())

        if service_ids:
            result = await db.execute(
                text("""
                    SELECT service_id
                    FROM booking_items
                    WHERE booking_id = :id
                      AND service_id = ANY(:ids)
                """),
                {
                    "id": booking_id,
                    "ids": service_ids,
                },
            )

            existing_ids = {row[0] for row in result.fetchall()}

            if existing_ids != set(service_ids):
                raise HTTPException(
                    400,
                    "Some services do not belong to this booking",
                )

        # 7. Update problem descriptions.
        for service_id, description in problem_descriptions.items():
            await db.execute(
                text("""
                    UPDATE booking_items
                    SET problem_description = :description
                    WHERE booking_id = :booking_id
                      AND service_id = :service_id
                """),
                {
                    "description": description,
                    "booking_id": booking_id,
                    "service_id": service_id,
                },
            )

        # 8. Update appointment time.
        if appointment_at is not None:
            await db.execute(
                text("""
                    UPDATE bookings
                    SET appointment_at = :appointment_at
                    WHERE booking_id = :booking_id
                """),
                {
                    "appointment_at": appointment_at,
                    "booking_id": booking_id,
                },
            )

        # 9. Update service address.
        if service_address is not None:
            await db.execute(
                text("""
                    UPDATE bookings
                    SET service_address = :address
                    WHERE booking_id = :booking_id
                """),
                {
                    "address": service_address,
                    "booking_id": booking_id,
                },
            )

        # 10. Retrieve updated booking.
        result = await db.execute(
            text("""
                SELECT booking_id, appointment_at, service_address, status
                FROM bookings
                WHERE booking_id = :id
            """),
            {"id": booking_id},
        )

        updated_booking = result.mappings().one()

    return {
        "message": "Booking updated successfully",
        **dict(updated_booking),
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