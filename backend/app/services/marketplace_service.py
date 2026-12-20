"""Marketplace discovery. All SQL fragments are internal constants, never caller input."""
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.search_schema import MarketplaceSort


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
    db: AsyncSession, *, providers: bool, keyword: str | None = None,
    category_id: UUID | None = None, category_name: str | None = None,
    service_name: str | None = None, min_price: float | None = None, max_price: float | None = None,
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
            count(*) AS service_count, min(s.price) AS min_price, max(s.price) AS max_price
        """
        group = "GROUP BY p.id, m.is_verified, m.average_rating, d.distance_km, m.completed_jobs"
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
        SELECT {columns}, m.is_verified, m.average_rating,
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
    return {"count": len(items), "providers" if providers else "services": items}
