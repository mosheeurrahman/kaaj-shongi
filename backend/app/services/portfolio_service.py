import logging
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.image_uploads import PROVIDER_IMAGE_BUCKET, read_provider_image


MAX_IMAGES = 5


async def get_public_image_url(bucket, file_location: str) -> str:
    # Support existing URLs as well as new Supabase storage paths.
    if file_location.startswith(("http://", "https://")):
        return file_location

    return await bucket.get_public_url(file_location)


async def load_service_portfolios(db: AsyncSession, bucket, service_ids: list[UUID], *, include_service_id: bool):
    if not service_ids:
        return {}

    result = await db.execute(
        text("""
            SELECT id, service_id, added_date, file_location
            FROM portfolio
            WHERE service_id = ANY(:service_ids)
            ORDER BY added_date DESC
        """),
        {"service_ids": service_ids},
    )
    portfolios = {}
    for row in result.mappings():
        image = {
            "id": row["id"],
            "added_date": row["added_date"],
            "file_location": await get_public_image_url(bucket, row["file_location"]),
        }
        if include_service_id:
            image["service_id"] = row["service_id"]
        portfolios.setdefault(row["service_id"], []).append(image)
    return portfolios


async def add_portfolio(
    supabase,
    service_id: UUID,
    files: list[UploadFile],
    current_user: dict,
    db: AsyncSession,
):
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can manage portfolios.",
        )

    if not 1 <= len(files) <= MAX_IMAGES:
        raise HTTPException(
            status_code=400,
            detail="Upload minimum 1 and maximum 5 images.",
        )

    provider_id = current_user["user_id"]
    bucket = supabase.storage.from_(PROVIDER_IMAGE_BUCKET)

    # Validate the entire selection before the first storage write.
    validated_files = [
        await read_provider_image(file, "Each image must be under 5 MB.")
        for file in files
    ]
    uploaded_paths = []

    try:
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

        saved_images = []

        for content, content_type, extension in validated_files:
            path = (
                f"{provider_id}/{service_id}/{uuid4().hex}.{extension}"
            )

            await bucket.upload(
                path,
                content,
                {
                    "content-type": content_type,
                    "upsert": "false",
                },
            )

            uploaded_paths.append(path)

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
                    RETURNING id, service_id, added_date, file_location
                """),
                {
                    "service_id": str(service_id),
                    "file_location": path,
                },
            )

            portfolio = result.mappings().one()

            saved_images.append({
                "id": portfolio["id"],
                "service_id": portfolio["service_id"],
                "added_date": portfolio["added_date"],
                "file_location": await get_public_image_url(
                    bucket, portfolio["file_location"]
                ),
            })

        await db.commit()

        return {
            "message": "Portfolio images uploaded successfully.",
            "portfolio": saved_images,
        }

    except Exception:
        await db.rollback()

        if uploaded_paths:
            try:
                await bucket.remove(uploaded_paths)
            except Exception:
                logging.exception(
                    "Failed to clean up uploaded portfolio images."
                )

        raise


async def get_portfolio(
    supabase,
    service_id: UUID,
    db: AsyncSession,
):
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
            ORDER BY p.added_date DESC
        """),
        {"service_id": str(service_id)},
    )

    portfolios = result.mappings().all()

    if not portfolios:
        return []

    bucket = supabase.storage.from_(PROVIDER_IMAGE_BUCKET)

    return [
        {
            "id": portfolio["id"],
            "service_id": portfolio["service_id"],
            "added_date": portfolio["added_date"],
            "file_location": await get_public_image_url(
                bucket, portfolio["file_location"]
            ),
        }
        for portfolio in portfolios
    ]


async def delete_portfolio(
    supabase,
    service_id: UUID,
    portfolio_id: UUID,
    current_user: dict,
    db: AsyncSession,
):
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can manage portfolios.",
        )

    provider_id = current_user["user_id"]
    bucket = supabase.storage.from_(PROVIDER_IMAGE_BUCKET)

    try:
        result = await db.execute(
            text("""
                SELECT p.file_location
                FROM portfolio p
                JOIN services s
                    ON s.service_id = p.service_id
                WHERE p.id = :portfolio_id
                  AND p.service_id = :service_id
                  AND s.provider_id = :provider_id
            """),
            {
                "portfolio_id": str(portfolio_id),
                "service_id": str(service_id),
                "provider_id": provider_id,
            },
        )

        portfolio = result.mappings().one_or_none()

        if portfolio is None:
            raise HTTPException(
                status_code=404,
                detail="Portfolio image not found.",
            )

        file_location = portfolio["file_location"]

        await db.execute(
            text("""
                DELETE FROM portfolio
                WHERE id = :portfolio_id
            """),
            {"portfolio_id": str(portfolio_id)},
        )

        await db.commit()

        # Remove the image from Supabase after deleting its DB record.
        if not file_location.startswith(("http://", "https://")):
            try:
                await bucket.remove([file_location])
            except Exception:
                logging.exception(
                    "Database record deleted, but Supabase image removal failed."
                )

        return {
            "message": "Portfolio image successfully deleted."
        }

    except Exception:
        await db.rollback()
        raise
