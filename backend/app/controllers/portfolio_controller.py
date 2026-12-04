from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.portfolio_schema import PortfolioCreate


async def lock_owned_service(
    db: AsyncSession,
    service_id: UUID,
    current_user: dict,
    *,
    active_only: bool = False,
    missing_detail: str = "Service not found.",
):
    if current_user["role"] != "provider":
        raise HTTPException(403, "Only providers can manage portfolios.")

    # All portfolio writers serialize on the same parent row, even before a link exists.
    result = await db.execute(
        text("""
            SELECT active
            FROM services
            WHERE service_id = :service_id AND provider_id = :provider_id
            FOR UPDATE
        """),
        {"service_id": service_id, "provider_id": current_user["user_id"]},
    )
    active = result.scalar_one_or_none()
    if active is None or (active_only and not active):
        raise HTTPException(404, missing_detail)


async def find_portfolio(db: AsyncSession, service_id: UUID):
    result = await db.execute(
        text("""
            SELECT id, service_id, added_date, file_location AS folder_url
            FROM portfolio
            WHERE service_id = :service_id
            LIMIT 2
        """),
        {"service_id": service_id},
    )
    links = result.mappings().all()
    if len(links) > 1:
        raise HTTPException(409, "Multiple portfolio links exist for this service.")
    return links[0] if links else None


async def add_portfolio(
    service_id: UUID, data: PortfolioCreate, current_user: dict, db: AsyncSession
):
    async with db.begin():
        await lock_owned_service(db, service_id, current_user, active_only=True)
        if await find_portfolio(db, service_id) is not None:
            raise HTTPException(409, "A portfolio folder already exists for this service.")

        result = await db.execute(
            text("""
                INSERT INTO portfolio (service_id, file_location)
                VALUES (:service_id, :folder_url)
                RETURNING id, service_id, added_date, file_location AS folder_url
            """),
            {"service_id": service_id, "folder_url": str(data.folder_url)},
        )
        return dict(result.mappings().one())


async def get_portfolio(service_id: UUID, db: AsyncSession):
    result = await db.execute(
        text("""
            SELECT p.id, p.service_id, p.added_date, p.file_location AS folder_url
            FROM portfolio p
            JOIN services s ON s.service_id = p.service_id
            WHERE p.service_id = :service_id AND s.active = TRUE
            LIMIT 2
        """),
        {"service_id": service_id},
    )
    links = result.mappings().all()
    if not links:
        raise HTTPException(404, "Portfolio not found.")
    if len(links) > 1:
        raise HTTPException(409, "Multiple portfolio links exist for this service.")
    return dict(links[0])


async def replace_portfolio(
    service_id: UUID, data: PortfolioCreate, current_user: dict, db: AsyncSession
):
    async with db.begin():
        await lock_owned_service(db, service_id, current_user)
        existing = await find_portfolio(db, service_id)
        if existing is None:
            raise HTTPException(404, "Portfolio not found.")

        result = await db.execute(
            text("""
                UPDATE portfolio
                SET file_location = :folder_url
                WHERE id = :portfolio_id
                RETURNING id, service_id, added_date, file_location AS folder_url
            """),
            {"portfolio_id": existing["id"], "folder_url": str(data.folder_url)},
        )
        return dict(result.mappings().one())


async def delete_portfolio(service_id: UUID, current_user: dict, db: AsyncSession):
    async with db.begin():
        await lock_owned_service(db, service_id, current_user, missing_detail="Portfolio not found.")
        existing = await find_portfolio(db, service_id)
        if existing is None:
            raise HTTPException(404, "Portfolio not found.")

        await db.execute(
            text("DELETE FROM portfolio WHERE id = :portfolio_id"),
            {"portfolio_id": existing["id"]},
        )
    return {"message": "Portfolio successfully deleted."}
