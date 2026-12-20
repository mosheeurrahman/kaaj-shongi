
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.service_schema import ServiceCreate, ServiceUpdate


async def create_service(
    data: ServiceCreate,
    current_user: dict,
    db: AsyncSession,
):
    # Only providers can create services.
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can create services.",
        )

    provider_id = current_user["user_id"]

    try:
        # Check whether the selected category exists and is active.
        category_result = await db.execute(
            text("""
                SELECT id
                FROM categories
                WHERE id = :category_id
                  AND active = TRUE
            """),
            {"category_id": str(data.category_id)},
        )

        if category_result.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=404,
                detail="Category not found or inactive.",
            )

        # Insert the new service.
        result = await db.execute(
            text("""
                INSERT INTO services (
                    provider_id,
                    category_id,
                    service_name,
                    description,
                    price,
                    included_details,
                    excluded_details
                )
                VALUES (
                    :provider_id,
                    :category_id,
                    :service_name,
                    :description,
                    :price,
                    :included_details,
                    :excluded_details
                )
                RETURNING
                    service_id,
                    provider_id,
                    category_id,
                    service_name,
                    description,
                    price,
                    included_details,
                    excluded_details,
                    active
            """),
            {
                "provider_id": provider_id,
                "category_id": str(data.category_id),
                "service_name": data.service_name,
                "description": data.description,
                "price": data.price,
                "included_details": data.included_details,
                "excluded_details": data.excluded_details,
            },
        )

        service = result.mappings().one()

        await db.commit()

        return dict(service)

    except HTTPException:
        await db.rollback()
        raise


async def list_services(
    db: AsyncSession,
):
    result = await db.execute(
        text("""
            SELECT
                service_id,
                provider_id,
                category_id,
                service_name,
                description,
                price,
                included_details,
                excluded_details,
                active
            FROM services
            WHERE active = TRUE
            ORDER BY service_name ASC
        """)
    )

    services = result.mappings().all()

    return [dict(service) for service in services]


async def get_service(
    service_id: UUID,
    db: AsyncSession,
):
    result = await db.execute(
        text("""
            SELECT
                service_id,
                provider_id,
                category_id,
                service_name,
                description,
                price,
                included_details,
                excluded_details,
                active
            FROM services
            WHERE service_id = :service_id
              AND active = TRUE
        """),
        {"service_id": str(service_id)},
    )

    service = result.mappings().one_or_none()

    if service is None:
        raise HTTPException(
            status_code=404,
            detail="Service not found.",
        )

    return dict(service)


async def update_service(
    service_id: UUID,
    data: ServiceUpdate,
    current_user: dict,
    db: AsyncSession,
):
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can update services.",
        )

    provider_id = current_user["user_id"]

    # Get only fields that the provider actually supplied.
    update_data = data.model_dump(exclude_unset=True)

    if not update_data:
        raise HTTPException(
            status_code=400,
            detail="No fields provided for update.",
        )

    # Prevent null values in database-required fields.
    required_fields = ("category_id", "service_name", "price", "active")

    for field in required_fields:
        if field in update_data and update_data[field] is None:
            raise HTTPException(
                status_code=422,
                detail=f"{field} cannot be null.",
            )

    try:
        # Confirm that this service belongs to the current provider.
        result = await db.execute(
            text("""
                SELECT service_id
                FROM services
                WHERE service_id = :service_id
                  AND provider_id = :provider_id
            """),
            {
                "service_id": str(service_id),
                "provider_id": provider_id,
            },
        )

        if result.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=404,
                detail="Service not found.",
            )

        # If a new category is provided, confirm it is active.
        if update_data.get("category_id") is not None:
            category_result = await db.execute(
                text("""
                    SELECT id
                    FROM categories
                    WHERE id = :category_id
                      AND active = TRUE
                """),
                {
                    "category_id": str(update_data["category_id"]),
                },
            )

            if category_result.scalar_one_or_none() is None:
                raise HTTPException(
                    status_code=404,
                    detail="Category not found or inactive.",
                )

        # Build the SQL update using only allowed column names.
        allowed_fields = {
            "category_id",
            "service_name",
            "description",
            "price",
            "included_details",
            "excluded_details",
            "active",
        }

        update_data = {
            key: value
            for key, value in update_data.items()
            if key in allowed_fields
        }

        set_clause = ", ".join(
            f"{key} = :{key}" for key in update_data
        )

        update_data["service_id"] = str(service_id)

        updated_result = await db.execute(
            text(f"""
                UPDATE services
                SET {set_clause}
                WHERE service_id = :service_id
                  AND provider_id = :provider_id
                RETURNING
                    service_id,
                    provider_id,
                    category_id,
                    service_name,
                    description,
                    price,
                    included_details,
                    excluded_details,
                    active
            """),
            {
                **update_data,
                "provider_id": provider_id,
            },
        )

        updated_service = updated_result.mappings().one()

        await db.commit()

        return dict(updated_service)

    except HTTPException:
        await db.rollback()
        raise


async def delete_service(
    service_id: UUID,
    current_user: dict,
    db: AsyncSession,
):
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can delete services.",
        )

    provider_id = current_user["user_id"]

    try:
        # Check whether this service belongs to the current provider.
        service_result = await db.execute(
            text("""
                SELECT service_id
                FROM services
                WHERE service_id = :service_id
                  AND provider_id = :provider_id
                  AND active = TRUE
            """),
            {
                "service_id": str(service_id),
                "provider_id": provider_id,
            },
        )

        if service_result.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=404,
                detail="Service not found.",
            )

        
        # Check whether this service has an active or unresolved booking.
        booking_result = await db.execute(
            text("""
                SELECT EXISTS (
                    SELECT 1
                    FROM booking_items bi
                    JOIN bookings b
                      ON b.booking_id = bi.booking_id
                    WHERE bi.service_id = :service_id
                      AND b.status IN (
                          'pending',
                          'accepted',
                          'on_the_way',
                          'in_progress',
                          'awaiting_otp'
                      )
                )
            """),
            {
                "service_id": str(service_id),
            },
        )

        has_active_bookings = booking_result.scalar()

        if has_active_bookings:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This service cannot be deactivated because "
                    "it has pending or ongoing bookings."
                ),
            )


        # No pending or ongoing bookings exist, so deactivate the service.
        await db.execute(
            text("""
                UPDATE services
                SET active = FALSE
                WHERE service_id = :service_id
                  AND provider_id = :provider_id
            """),
            {
                "service_id": str(service_id),
                "provider_id": provider_id,
            },
        )

        await db.commit()

        return {
            "message": "Service successfully deactivated."
        }

    except HTTPException:
        await db.rollback()
        raise


async def get_service_details(
    db: AsyncSession,
    service_id: UUID,
):
    query = text("""
        SELECT
            s.service_id,
            s.provider_id,
            s.category_id,
            s.service_name,
            s.description,
            s.price,
            s.included_details,
            s.excluded_details,
            s.active,
            p.name AS provider_name, m.is_verified,
            p.phone_no AS provider_phone,
            p.address AS provider_address,
            c.name AS category_name
        FROM services s
        JOIN providers p ON s.provider_id = p.id
        JOIN provider_verification_metrics m ON m.provider_id = p.id
        JOIN categories c ON s.category_id = c.id
        WHERE s.service_id = :service_id
          AND s.active = TRUE
    """)

    result = await db.execute(
        query,
        {"service_id": str(service_id)},
    )

    service = result.mappings().one_or_none()

    return dict(service) if service else None
