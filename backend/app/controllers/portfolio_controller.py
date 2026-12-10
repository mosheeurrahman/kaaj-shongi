
import logging
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, UploadFile
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_IMAGES = 5
BUCKET_NAME = "portfolio_image"


async def get_public_image_url(bucket, file_location: str) -> str:
    # Support existing URLs as well as new Supabase storage paths.
    if file_location.startswith(("http://", "https://")):
        return file_location

    return await bucket.get_public_url(file_location)


async def add_portfolio(
    request: Request,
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
    supabase = request.app.state.supabase
    bucket = supabase.storage.from_(BUCKET_NAME)

    validated_files = []
    uploaded_paths = []

    # Validate all files before uploading any of them.
    for file in files:
        content = await file.read(MAX_FILE_SIZE + 1)

        if not content or len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=400,
                detail="Each image must be under 5 MB.",
            )

        if content.startswith(b"\xff\xd8\xff"):
            content_type, extension = "image/jpeg", "jpg"
        elif content.startswith(b"\x89PNG\r\n\x1a\n"):
            content_type, extension = "image/png", "png"
        elif content[:4] == b"RIFF" and content[8:12] == b"WEBP":
            content_type, extension = "image/webp", "webp"
        else:
            raise HTTPException(
                status_code=400,
                detail="Only valid JPEG, PNG and WebP images are allowed.",
            )

        if file.content_type != content_type:
            raise HTTPException(
                status_code=400,
                detail="Image content does not match its file type.",
            )

        validated_files.append((content, content_type, extension))

    try:
        # Verify that this service belongs to the logged-in provider.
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
    request: Request,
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

    bucket = request.app.state.supabase.storage.from_(BUCKET_NAME)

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
    request: Request,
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
    bucket = request.app.state.supabase.storage.from_(BUCKET_NAME)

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
