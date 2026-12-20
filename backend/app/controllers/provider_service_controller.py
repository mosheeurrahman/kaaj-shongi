
from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers.portfolio_controller import get_public_image_url


async def get_provider_service_dashboard(
    request: Request,
    current_user: dict,
    db: AsyncSession,
):
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can access this dashboard.",
        )

    provider_id = current_user["user_id"]

    provider_result = await db.execute(
        text("""
            SELECT name, profile_pic_path
            FROM providers
            WHERE id = :provider_id
        """),
        {"provider_id": provider_id},
    )

    provider = provider_result.mappings().one_or_none()

    if provider is None:
        raise HTTPException(
            status_code=404,
            detail="Provider not found.",
        )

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
                c.name AS category_name
            FROM services s
            JOIN categories c ON s.category_id = c.id
            WHERE s.provider_id = :provider_id
            ORDER BY s.active DESC, s.service_name ASC
        """),
        {"provider_id": provider_id},
    )

    services = result.mappings().all()

    bucket = request.app.state.supabase.storage.from_("portfolio_image")
    photo = provider["profile_pic_path"]
    identity = {
        "name": provider["name"],
        "profile_pic_path": await get_public_image_url(bucket, photo) if photo else None,
    }
    if not services:
        return {**identity, "services": []}

    service_ids = [
        service["service_id"]
        for service in services
    ]

    portfolio_result = await db.execute(
        text("""
            SELECT
                id,
                service_id,
                added_date,
                file_location
            FROM portfolio
            WHERE service_id = ANY(:service_ids)
            ORDER BY added_date DESC
        """),
        {"service_ids": service_ids},
    )

    portfolios = portfolio_result.mappings().all()

    portfolio_by_service = {}

    for portfolio in portfolios:
        service_id = str(portfolio["service_id"])

        if service_id not in portfolio_by_service:
            portfolio_by_service[service_id] = []

        portfolio_by_service[service_id].append({
            "id": portfolio["id"],
            "service_id": portfolio["service_id"],
            "added_date": portfolio["added_date"],
            "file_location": await get_public_image_url(
                bucket,
                portfolio["file_location"],
            ),
        })

    return {
        **identity,
        "services": [
            {
                **dict(service),
                "portfolio": portfolio_by_service.get(
                    str(service["service_id"]),
                    [],
                ),
            }
            for service in services
        ],
    }


async def get_provider_service_details(
    request: Request,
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

    portfolio_result = await db.execute(
        text("""
            SELECT
                id,
                service_id,
                added_date,
                file_location
            FROM portfolio
            WHERE service_id = :service_id
            ORDER BY added_date DESC
        """),
        {"service_id": str(service_id)},
    )

    portfolios = portfolio_result.mappings().all()

    bucket = request.app.state.supabase.storage.from_(
        "portfolio_image"
    )

    portfolio = []

    for image in portfolios:
        portfolio.append({
            "id": image["id"],
            "service_id": image["service_id"],
            "added_date": image["added_date"],
            "file_location": await get_public_image_url(
                bucket,
                image["file_location"],
            ),
        })

    return {
        **dict(service),
        "portfolio": portfolio,
    }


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
