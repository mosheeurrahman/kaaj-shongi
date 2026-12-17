
# Feature 1.4: Service Search & Discovery — Member 4 (Fuad)

from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.distance_service import calculate_distance_km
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


async def search_services(
    db: AsyncSession,
    keyword: str | None = None,
    category_id: UUID | None = None,
    category_name: str | None = None,
    service_name: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    limit: int = 50,
    offset: int = 0,
):
    """Search and filter active services and their providers."""

    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(
            status_code=400,
            detail="min_price cannot be greater than max_price.",
        )

    filters = ["s.active = TRUE", "c.active = TRUE"]
    params: dict = {"limit": limit, "offset": offset}

    if keyword and keyword.strip():
        filters.append("""
            (
                s.service_name ILIKE :kw
                OR COALESCE(s.description, '') ILIKE :kw
                OR c.name ILIKE :kw
                OR p.name ILIKE :kw
            )
        """)
        params["kw"] = f"%{keyword.strip()}%"

    if category_id is not None:
        filters.append("c.id = :category_id")
        params["category_id"] = str(category_id)

    if category_name and category_name.strip():
        filters.append("LOWER(c.name) = LOWER(:category_name)")
        params["category_name"] = category_name.strip()

    if service_name and service_name.strip():
        filters.append("s.service_name ILIKE :service_name")
        params["service_name"] = f"%{service_name.strip()}%"

    if min_price is not None:
        filters.append("s.price >= :min_price")
        params["min_price"] = min_price

    if max_price is not None:
        filters.append("s.price <= :max_price")
        params["max_price"] = max_price

    where_clause = " AND ".join(filters)

    result = await db.execute(
        text(f"""
            SELECT
                s.service_id,
                s.service_name,
                s.description,
                s.price,
                s.included_details,
                s.excluded_details,
                c.id AS category_id,
                c.name AS category_name,
                p.id AS provider_id,
                p.name AS provider_name,
                p.address AS provider_address,
                p.profile_pic_path AS provider_profile_pic_path
            FROM services s
            JOIN categories c ON s.category_id = c.id
            JOIN providers p ON s.provider_id = p.id
            WHERE {where_clause}
            ORDER BY s.price ASC, s.service_name ASC
            LIMIT :limit OFFSET :offset
        """),
        params,
    )

    rows = result.mappings().all()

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
            "provider_id": row["provider_id"],
            "provider_name": row["provider_name"],
            "provider_address": row["provider_address"],
            "provider_profile_pic_path": row["provider_profile_pic_path"],
        }
        for row in rows
    ]

    return {"count": len(services), "services": services}


async def filter_providers(
    db: AsyncSession,
    keyword: str | None = None,
    category_id: UUID | None = None,
    service_name: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    radius_km: float = 10,
    limit: int = 50,
    offset: int = 0,
):
    """Search providers and optionally rank them by distance."""

    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(
            status_code=400,
            detail="min_price cannot be greater than max_price.",
        )

    if (latitude is None) != (longitude is None):
        raise HTTPException(
            status_code=400,
            detail="Both latitude and longitude are required for location search.",
        )

    filters = ["s.active = TRUE", "c.active = TRUE"]
    params: dict = {}

    if keyword and keyword.strip():
        filters.append("""
            (
                p.name ILIKE :kw
                OR COALESCE(p.bio, '') ILIKE :kw
                OR s.service_name ILIKE :kw
                OR c.name ILIKE :kw
            )
        """)
        params["kw"] = f"%{keyword.strip()}%"

    if category_id is not None:
        filters.append("c.id = :category_id")
        params["category_id"] = str(category_id)

    if service_name and service_name.strip():
        filters.append("s.service_name ILIKE :service_name")
        params["service_name"] = f"%{service_name.strip()}%"

    if min_price is not None:
        filters.append("s.price >= :min_price")
        params["min_price"] = min_price

    if max_price is not None:
        filters.append("s.price <= :max_price")
        params["max_price"] = max_price

    where_clause = " AND ".join(filters)

    # Apply pagination in SQL when no location search is requested.
    # For location searches, calculate distances before pagination.
    pagination = "" if latitude is not None else "LIMIT :limit OFFSET :offset"

    if latitude is None:
        params["limit"] = limit
        params["offset"] = offset

    result = await db.execute(
        text(f"""
            SELECT
                p.id,
                p.name,
                p.address,
                p.latitude,
                p.longitude,
                p.profile_pic_path,
                p.bio,
                COUNT(s.service_id) AS service_count,
                MIN(s.price) AS min_price,
                MAX(s.price) AS max_price
            FROM providers p
            JOIN services s ON s.provider_id = p.id
            JOIN categories c ON s.category_id = c.id
            WHERE {where_clause}
            GROUP BY
                p.id,
                p.name,
                p.address,
                p.latitude,
                p.longitude,
                p.profile_pic_path,
                p.bio
            ORDER BY p.name ASC
            {pagination}
        """),
        params,
    )

    providers = []

    for row in result.mappings().all():
        distance = None

        # Exclude providers without coordinates during location searches.
        if latitude is not None:
            if row["latitude"] is None or row["longitude"] is None:
                continue

            distance = calculate_distance_km(
                latitude,
                longitude,
                float(row["latitude"]),
                float(row["longitude"]),
            )

            # Exclude providers outside the selected radius.
            if distance > radius_km:
                continue

        providers.append({
            "id": row["id"],
            "name": row["name"],
            "address": row["address"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "distance_km": distance,
            "profile_pic_path": row["profile_pic_path"],
            "bio": row["bio"],
            "service_count": int(row["service_count"]),
            "min_price": (
                float(row["min_price"])
                if row["min_price"] is not None
                else None
            ),
            "max_price": (
                float(row["max_price"])
                if row["max_price"] is not None
                else None
            ),
        })

    if latitude is not None:
        # Sort nearest providers first.
        providers.sort(key=lambda provider: provider["distance_km"])

        # Apply pagination after distance filtering and sorting.
        providers = providers[offset:offset + limit]

    return {"count": len(providers), "providers": providers}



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
                created_at
            FROM providers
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
        "services": services,
    }
