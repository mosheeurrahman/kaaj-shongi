
# Feature 1.4: Service Search & Discovery — Member 4 (Fuad)

from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import marketplace_service
from app.controllers.portfolio_controller import get_public_image_url


async def get_categories(db: AsyncSession):
    """Return all active service categories along with active service counts."""
    result = await db.execute(
        text("""
            SELECT
                c.id,
                c.name,
                c.description,
                c.active,
                COUNT(s.service_id) AS service_count
            FROM categories c
            LEFT JOIN services s
                ON s.category_id = c.id AND s.active = TRUE
            WHERE c.active = TRUE
            GROUP BY c.id, c.name, c.description, c.active
            ORDER BY c.name ASC
        """)
    )

    rows = result.mappings().all()

    categories = [
        {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "active": row["active"],
            "service_count": int(row["service_count"]),
        }
        for row in rows
    ]

    return {"count": len(categories), "categories": categories}


async def search_services(db: AsyncSession, **filters):
    return await marketplace_service.search(db, providers=False, **filters)


async def filter_providers(db: AsyncSession, **filters):
    return await marketplace_service.search(db, providers=True, **filters)


async def get_provider_profile(
    request: Request,
    db: AsyncSession,
    provider_id: UUID,
):
    """Return a provider's profile, active services, and portfolio items."""

    provider_result = await db.execute(
        text("""
            SELECT
                id,
                name,
                email,
                phone_no,
                address,
                profile_pic_path,
                bio,
                created_at, m.is_verified, m.average_rating
            FROM providers p JOIN provider_verification_metrics m ON m.provider_id = p.id
            WHERE id = :provider_id
        """),
        {"provider_id": str(provider_id)},
    )

    provider = provider_result.mappings().first()

    if provider is None:
        raise HTTPException(
            status_code=404,
            detail="Provider not found.",
        )

    # Generate the public URL for the provider's profile picture.
    bucket = request.app.state.supabase.storage.from_("portfolio_image")

    profile_picture_url = None

    if provider["profile_pic_path"]:
        profile_picture_url = await get_public_image_url(
            bucket,
            provider["profile_pic_path"]
        )

    services_result = await db.execute(
        text("""
            SELECT
                s.service_id,
                s.service_name,
                s.description,
                s.price,
                s.included_details,
                s.excluded_details,
                c.id AS category_id,
                c.name AS category_name
            FROM services s
            JOIN categories c ON s.category_id = c.id
            WHERE s.provider_id = :provider_id
              AND s.active = TRUE
            ORDER BY s.service_name ASC
        """),
        {"provider_id": str(provider_id)},
    )

    service_rows = services_result.mappings().all()

    portfolio_by_service: dict[UUID, list[dict]] = {}

    if service_rows:
        service_ids = [
            str(row["service_id"])
            for row in service_rows
        ]

        portfolio_result = await db.execute(
            text("""
                SELECT
                    id,
                    service_id,
                    file_location,
                    added_date
                FROM portfolio
                WHERE service_id = ANY(:service_ids)
                ORDER BY added_date DESC
            """),
            {"service_ids": service_ids},
        )

        for item in portfolio_result.mappings().all():
            file_location = item["file_location"]

            if not file_location.startswith(("http://", "https://")):
                file_location = await get_public_image_url(
                    bucket,
                    file_location
                )

            portfolio_by_service.setdefault(
                item["service_id"], []
            ).append({
                "id": item["id"],
                "file_location": file_location,
                "added_date": item["added_date"],
            })

    services = [
        {
            "service_id": row["service_id"],
            "service_name": row["service_name"],
            "description": row["description"],
            "price": float(row["price"]),
            "included_details": row["included_details"],
            "excluded_details": row["excluded_details"],
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "portfolio": portfolio_by_service.get(
                row["service_id"], []
            ),
        }
        for row in service_rows
    ]

    return {
        "id": provider["id"],
        "name": provider["name"],
        "email": provider["email"],
        "phone_no": provider["phone_no"],
        "address": provider["address"],
        "profile_pic_path": profile_picture_url,
        "bio": provider["bio"],
        "created_at": provider["created_at"],
        "is_verified": provider["is_verified"],
        "average_rating": provider["average_rating"],
        "services": services,
    }
