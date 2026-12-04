from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.portfolio_schema import PortfolioCreate

async def add_portfolio(
    service_id: UUID,
    data: PortfolioCreate,
    current_user: dict,
    db: AsyncSession,
):
    # Only providers can add portfolio links.
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can manage portfolios.",
        )

    provider_id = current_user["user_id"]

    try:
        # Confirm that the service belongs to this provider.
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

        # Check whether a portfolio link already exists.
        existing_result = await db.execute(
            text("""
                SELECT id
                FROM portfolio
                WHERE service_id = :service_id
            """),
            {"service_id": str(service_id)},
        )

        if existing_result.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=409,
                detail="A portfolio folder already exists for this service.",
            )

        # Save the Google Drive folder link.
        result = await db.execute(
            text("""
                INSERT INTO portfolio (
                    service_id,
                    file_location
                )
                VALUES (
                    :service_id,
                    :file_location
                )
                RETURNING
                    id,
                    service_id,
                    added_date,
                    file_location
            """),
            {
                "service_id": str(service_id),
                "file_location": str(data.folder_url),
            },
        )

        portfolio = result.mappings().one()

        await db.commit()

        return {
            "id": portfolio["id"],
            "service_id": portfolio["service_id"],
            "added_date": portfolio["added_date"],
            "folder_url": portfolio["file_location"],
        }

    except HTTPException:
        await db.rollback()
        raise


async def get_portfolio(
    service_id: UUID,
    db: AsyncSession,
):
    # Retrieve the portfolio folder for this service.
    result = await db.execute(
        text("""
            SELECT
                p.id,
                p.service_id,
                p.added_date,
                p.file_location
            FROM portfolio p
            JOIN services s
                ON s.service_id = p.service_id
            WHERE p.service_id = :service_id
              AND s.active = TRUE
        """),
        {"service_id": str(service_id)},
    )

    portfolio = result.mappings().one_or_none()

    if portfolio is None:
        raise HTTPException(
            status_code=404,
            detail="Portfolio not found.",
        )

    return {
        "id": portfolio["id"],
        "service_id": portfolio["service_id"],
        "added_date": portfolio["added_date"],
        "folder_url": portfolio["file_location"],
    }


async def delete_portfolio(
    service_id: UUID,
    current_user: dict,
    db: AsyncSession,
):
    # Only providers can delete portfolio links.
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can manage portfolios.",
        )

    provider_id = current_user["user_id"]

    try:
        # Delete only if the service belongs to this provider.
        result = await db.execute(
            text("""
                DELETE FROM portfolio p
                USING services s
                WHERE p.service_id = s.service_id
                  AND p.service_id = :service_id
                  AND s.provider_id = :provider_id
                RETURNING p.id
            """),
            {
                "service_id": str(service_id),
                "provider_id": provider_id,
            },
        )

        deleted_portfolio = result.scalar_one_or_none()

        if deleted_portfolio is None:
            raise HTTPException(
                status_code=404,
                detail="Portfolio not found.",
            )

        await db.commit()

        return {
            "message": "Portfolio successfully deleted."
        }

    except HTTPException:
        await db.rollback()
        raise
