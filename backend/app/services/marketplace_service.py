"""Marketplace discovery. All SQL fragments are internal constants, never caller input."""
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.image_uploads import PROVIDER_IMAGE_BUCKET
from app.schemas.search_schema import MarketplaceSort
from app.services.portfolio_service import get_public_image_url, load_service_portfolios


# Haversine distance in km. Filter on full precision before displaying rounded distances.
DISTANCE_JOIN = """
    CROSS JOIN LATERAL (
        SELECT CASE WHEN p.latitude IS NOT NULL AND p.longitude IS NOT NULL THEN
            12742 * asin(sqrt(least(1.0,
                power(sin(radians(p.latitude - origin.latitude) / 2), 2) +
                cos(radians(origin.latitude)) * cos(radians(p.latitude)) *
                power(sin(radians(p.longitude - origin.longitude) / 2), 2)
            )))
        END AS distance_km
    ) d
"""
RECOMMENDED = "m.is_verified DESC, m.average_rating DESC, d.distance_km, m.completed_jobs DESC"


async def customer_location(db: AsyncSession, customer_id: UUID):
    result = await db.execute(text("""
        SELECT address, latitude, longitude FROM customers
        WHERE id=:id AND latitude IS NOT NULL AND longitude IS NOT NULL
    """), {"id": customer_id})
    return result.mappings().first()


async def search(
    db: AsyncSession, *, providers: bool, supabase=None, keyword: str | None = None,
    category_id: UUID | None = None, category_name: str | None = None,
    service_name: str | None = None, min_price: float | None = None, max_price: float | None = None,
    min_rating: float | None = None,
    latitude: float | None = None, longitude: float | None = None, radius_km: float = 10,
    sort: MarketplaceSort = "recommended", limit: int = 50, offset: int = 0,
):
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(400, "min_price cannot be greater than max_price.")
    if (latitude is None) != (longitude is None) or (sort == "nearest" and latitude is None):
        raise HTTPException(400, "Both latitude and longitude are required for location search.")

    filters = ["s.active", "c.active"]
    params = {"limit": limit, "offset": offset}
    if keyword and keyword.strip():
        description = "p.bio" if providers else "s.description"
        filters.append(f"""(p.name ILIKE :kw OR s.service_name ILIKE :kw OR c.name ILIKE :kw
                            OR COALESCE({description}, '') ILIKE :kw)""")
        params["kw"] = f"%{keyword.strip()}%"
    if category_id is not None:
        filters.append("c.id = :category_id")
        params["category_id"] = category_id
    if category_name and category_name.strip():
        filters.append("LOWER(c.name) = LOWER(:category_name)")
        params["category_name"] = category_name.strip()
    if service_name and service_name.strip():
        filters.append("s.service_name ILIKE :service_name")
        params["service_name"] = f"%{service_name.strip()}%"
    if min_rating is not None:
        filters.append("m.average_rating >= :min_rating")
        params["min_rating"] = min_rating
    if min_price is not None:
        filters.append("s.price >= :min_price")
        params["min_price"] = min_price
    if max_price is not None:
        filters.append("s.price <= :max_price")
        params["max_price"] = max_price

    distance_join = "CROSS JOIN (SELECT NULL::double precision AS distance_km) d"
    if latitude is not None:
        distance_join = """
            CROSS JOIN (SELECT CAST(:latitude AS float8) AS latitude,
                               CAST(:longitude AS float8) AS longitude) origin
        """ + DISTANCE_JOIN
        filters.append("d.distance_km <= :radius_km")
        params.update(latitude=latitude, longitude=longitude, radius_km=radius_km)

    if providers:
        columns = """
            p.id, p.name, p.address, p.latitude, p.longitude, p.profile_pic_path, p.bio,
            (array_agg(s.service_name ORDER BY s.service_name, s.service_id))[1:3] AS service_names,
            count(*) AS service_count, min(s.price) AS min_price, max(s.price) AS max_price
        """
        group = "GROUP BY p.id, m.is_verified, m.average_rating, m.review_count, d.distance_km, m.completed_jobs"
        price_order = "min(s.price)"
        tie_breaker = "p.name, p.id"
    else:
        columns = """
            s.service_id, s.service_name, s.description, s.price, s.included_details, s.excluded_details,
            c.id AS category_id, c.name AS category_name, p.id AS provider_id, p.name AS provider_name,
            p.address AS provider_address, p.profile_pic_path AS provider_profile_pic_path
        """
        group = ""
        price_order = "s.price"
        tie_breaker = "s.price, s.service_name, s.service_id"

    ordering = {"recommended": RECOMMENDED, "lowest_price": price_order, "nearest": "d.distance_km"}[sort]
    rows = await db.execute(text(f"""
        SELECT {columns}, m.is_verified, m.average_rating, m.review_count,
               round(d.distance_km::numeric, 2) AS distance_km
        FROM services s
        JOIN categories c ON s.category_id = c.id
        JOIN providers p ON s.provider_id = p.id
        JOIN provider_verification_metrics m ON m.provider_id = p.id
        {distance_join}
        WHERE {" AND ".join(filters)}
        {group}
        ORDER BY {ordering}, {tie_breaker}
        LIMIT :limit OFFSET :offset
    """), params)
    items = rows.mappings().all()
    if not providers:
        return {"count": len(items), "services": items}

    # Resolve public storage paths for just this page, without fetching full profiles.
    profiles = [dict(row) for row in items]
    if supabase and profiles:
        bucket = supabase.storage.from_(PROVIDER_IMAGE_BUCKET)
        for profile in profiles:
            if profile["profile_pic_path"]:
                profile["profile_pic_url"] = await get_public_image_url(bucket, profile["profile_pic_path"])
    return {"count": len(profiles), "providers": profiles}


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


async def get_provider_profile(
    supabase,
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

    bucket = supabase.storage.from_(PROVIDER_IMAGE_BUCKET)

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

    portfolio_by_service = await load_service_portfolios(
        db, bucket, [row["service_id"] for row in service_rows], include_service_id=False,
    )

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
