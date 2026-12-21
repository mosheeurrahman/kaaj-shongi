from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.image_uploads import PROVIDER_IMAGE_BUCKET
from app.services.portfolio_service import get_public_image_url, load_service_portfolios


async def get_provider_service_dashboard(
    supabase,
    current_user: dict,
    db: AsyncSession,
):
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can access this dashboard.",
        )

    provider_id = current_user["user_id"]

    # Keep the provider row even when no services have been created.
    result = await db.execute(
        text("""
            SELECT p.name, p.profile_pic_path,
                   s.service_id, s.provider_id, s.category_id, s.service_name,
                   s.description, s.price, s.included_details, s.excluded_details,
                   s.active, c.name AS category_name
            FROM providers p
            LEFT JOIN services s ON s.provider_id = p.id
            LEFT JOIN categories c ON c.id = s.category_id
            WHERE p.id = :provider_id
            ORDER BY s.active DESC, s.service_name ASC
        """),
        {"provider_id": provider_id},
    )
    rows = result.mappings().all()
    if not rows:
        raise HTTPException(404, "Provider not found.")

    bucket = supabase.storage.from_(PROVIDER_IMAGE_BUCKET)
    provider = rows[0]
    photo = provider["profile_pic_path"]
    service_ids = [row["service_id"] for row in rows if row["service_id"] is not None]
    portfolios = await load_service_portfolios(db, bucket, service_ids, include_service_id=True)
    services = []
    for row in rows:
        if row["service_id"] is None:
            continue
        service = dict(row)
        del service["name"], service["profile_pic_path"]
        service["portfolio"] = portfolios.get(row["service_id"], [])
        services.append(service)

    return {
        "name": provider["name"],
        "profile_pic_path": await get_public_image_url(bucket, photo) if photo else None,
        "services": services,
    }


async def get_provider_service_details(
    supabase,
    service_id: UUID,
    current_user: dict,
    db: AsyncSession,
):
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can view their own services.",
        )

    provider_id = current_user["user_id"]

    result = await db.execute(
        text("""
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
              AND s.provider_id = :provider_id
        """),
        {
            "service_id": str(service_id),
            "provider_id": provider_id,
        },
    )

    service = result.mappings().one_or_none()

    if service is None:
        raise HTTPException(
            status_code=404,
            detail="Service not found.",
        )

    bucket = supabase.storage.from_(PROVIDER_IMAGE_BUCKET)
    portfolios = await load_service_portfolios(db, bucket, [service_id], include_service_id=True)
    return {**service, "portfolio": portfolios.get(service_id, [])}


async def reactivate_provider_service(
    service_id: UUID,
    current_user: dict,
    db: AsyncSession,
):
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can reactivate services.",
        )

    provider_id = current_user["user_id"]

    try:
        result = await db.execute(
            text("""
                UPDATE services
                SET active = TRUE
                WHERE service_id = :service_id
                  AND provider_id = :provider_id
                  AND active = FALSE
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
                "service_id": str(service_id),
                "provider_id": provider_id,
            },
        )

        service = result.mappings().one_or_none()

        if service is None:
            raise HTTPException(
                status_code=404,
                detail="Deactivated service not found.",
            )

        await db.commit()

        return {
            "message": "Service successfully reactivated.",
            "service": dict(service),
        }

    except HTTPException:
        await db.rollback()
        raise
