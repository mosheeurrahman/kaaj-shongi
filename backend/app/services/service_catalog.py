from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.service_schema import ServiceCreate, ServiceUpdate


async def require_active_category(db: AsyncSession, category_id: UUID) -> None:
    category = await db.scalar(
        text("SELECT id FROM categories WHERE id = :category_id AND active = TRUE"),
        {"category_id": str(category_id)},
    )
    if category is None:
        raise HTTPException(404, "Category not found or inactive.")


async def create_service(
    data: ServiceCreate,
    current_user: dict,
    db: AsyncSession,
):
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can create services.",
        )

    provider_id = current_user["user_id"]

    try:
        await require_active_category(db, data.category_id)

        result = await db.execute(text("""
            INSERT INTO services (
                provider_id, category_id, service_name, description, price, included_details, excluded_details
            ) VALUES (
                :provider_id, :category_id, :service_name, :description, :price, :included_details, :excluded_details
            )
            RETURNING service_id, provider_id, category_id, service_name, description, price,
                      included_details, excluded_details, active
        """), {**data.model_dump(), "provider_id": provider_id})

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


async def require_owned_service(db: AsyncSession, service_id: UUID, provider_id: UUID, *, active_only=False):
    """Hide other providers' services using the same response as a missing service."""
    active = "AND active = TRUE" if active_only else ""
    found = await db.scalar(text(f"""
        SELECT service_id FROM services
        WHERE service_id = :service_id AND provider_id = :provider_id {active}
    """), {"service_id": str(service_id), "provider_id": provider_id})
    if found is None:
        raise HTTPException(404, "Service not found.")


def _service_changes(data: ServiceUpdate) -> dict:
    """Allow only editable SQL columns, distinguishing omitted fields from explicit nulls."""
    required = ("category_id", "service_name", "price", "active")
    allowed = {*required, "description", "included_details", "excluded_details"}
    changes = data.model_dump(exclude_unset=True, include=allowed)
    if not changes:
        raise HTTPException(400, "No fields provided for update.")
    for field in required:
        if field in changes and changes[field] is None:
            raise HTTPException(422, f"{field} cannot be null.")
    return changes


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

    changes = _service_changes(data)
    owner = {"service_id": str(service_id), "provider_id": provider_id}
    try:
        if "category_id" in changes:
            # Check ownership before exposing whether the requested category exists.
            await require_owned_service(db, service_id, provider_id)
            await require_active_category(db, changes["category_id"])

        assignments = ", ".join(f"{column} = :{column}" for column in changes)
        result = await db.execute(text(f"""
            UPDATE services SET {assignments}
            WHERE service_id = :service_id AND provider_id = :provider_id
            RETURNING service_id, provider_id, category_id, service_name, description, price,
                      included_details, excluded_details, active
        """), {**changes, **owner})
        updated_service = result.mappings().one_or_none()
        if updated_service is None:
            raise HTTPException(404, "Service not found.")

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
        await require_owned_service(db, service_id, provider_id, active_only=True)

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

    if service is None:
        raise HTTPException(404, "Service not found")
    return dict(service)
