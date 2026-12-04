
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from uuid import UUID


async def get_service_details(db: AsyncSession, service_id: UUID):
    query = text("""
        SELECT s.service_id, s.service_name, s.description,s.price,
            p.id AS provider_id,
            p.name AS provider_name,
            p.phone_no AS provider_phone,
            p.address AS provider_address,
            c.id AS category_id,
            c.name AS category_name
        FROM services s
        JOIN providers p ON s.provider_id = p.id
        JOIN categories c ON s.category_id = c.id
        WHERE s.service_id = :service_id
    """)

    result = await db.execute(query, {"service_id": service_id})

    service = result.mappings().one_or_none()

    return service