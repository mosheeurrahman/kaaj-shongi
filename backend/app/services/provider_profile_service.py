import logging
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.core.image_uploads import PROVIDER_IMAGE_BUCKET, read_provider_image
from app.schemas.provider_profile_schema import ProviderProfileUpdate


async def update_provider_profile(
    db: AsyncSession,
    current_user: dict,
    data: ProviderProfileUpdate,
):
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can update their profiles.",
        )

    provider_id = current_user["user_id"]

    try:
        result = await db.execute(
            text("""
                SELECT EXISTS (
                    SELECT 1 FROM providers
                    WHERE LOWER(email) = LOWER(:email) AND id != :provider_id
                ) AS email_taken
                FROM providers
                WHERE id = :provider_id
            """),
            {"provider_id": provider_id, "email": str(data.email)},
        )

        existing_profile = result.mappings().one_or_none()

        if existing_profile is None:
            raise HTTPException(
                status_code=404,
                detail="Provider account not found.",
            )

        if existing_profile["email_taken"]:
            raise HTTPException(
                status_code=409,
                detail="This email is already used by another provider.",
            )

        update_result = await db.execute(
            text("""
                UPDATE providers
                SET name = :name,
                    email = :email,
                    phone_no = :phone_no,
                    address = COALESCE(:address, address),
                    bio = :bio,
                    latitude = COALESCE(:latitude, latitude),
                    longitude = COALESCE(:longitude, longitude)
                WHERE id = :provider_id
                RETURNING
                    id,
                    name,
                    email,
                    phone_no,
                    address,
                    profile_pic_path,
                    bio,
                    created_at,
                    latitude,
                    longitude
            """),
            {
                "provider_id": provider_id,
                "name": data.name,
                "email": str(data.email),
                "phone_no": data.phone_no,
                "address": data.address,
                "bio": data.bio,
                "latitude": data.latitude,
                "longitude": data.longitude,
            },
        )

        updated_profile = update_result.mappings().one()

        await db.commit()

        return dict(updated_profile)

    except HTTPException:
        await db.rollback()
        raise

    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This email is already used by another provider.",
        )


async def upload_provider_profile_picture(
    supabase,
    db: AsyncSession,
    current_user: dict,
    file: UploadFile,
):
    if current_user["role"] != "provider":
        raise HTTPException(
            status_code=403,
            detail="Only providers can update their profile pictures.",
        )

    provider_id = str(current_user["user_id"])

    content, content_type, extension = await read_provider_image(file, "Profile picture must be under 5 MB.")
    bucket = supabase.storage.from_(PROVIDER_IMAGE_BUCKET)
    folder = f"provider-profiles/{provider_id}/"
    path = f"{folder}{uuid4().hex}.{extension}"
    uploaded = False

    try:
        await bucket.upload(
            path,
            content,
            {
                "content-type": content_type,
                "upsert": "false",
            },
        )

        uploaded = True

        result = await db.execute(
            text("""
                SELECT profile_pic_path
                FROM providers
                WHERE id = :provider_id
            """),
            {"provider_id": provider_id},
        )

        existing = result.mappings().one_or_none()

        if existing is None:
            raise HTTPException(
                status_code=404,
                detail="Provider account not found.",
            )

        old_path = existing["profile_pic_path"]

        await db.execute(
            text("""
                UPDATE providers
                SET profile_pic_path = :path
                WHERE id = :provider_id
            """),
            {
                "path": path,
                "provider_id": provider_id,
            },
        )

        await db.commit()

        # Never delete legacy URLs or another provider's files.
        if old_path and old_path.startswith(folder):
            try:
                await bucket.remove([old_path])
            except Exception:
                logging.exception("Could not delete the previous profile picture.")

        public_url = await bucket.get_public_url(path)

        return {
            "message": "Profile picture updated successfully.",
            "profile_pic_path": public_url,
        }

    except Exception as error:
        await db.rollback()
        if uploaded:
            try:
                await bucket.remove([path])
            except Exception:
                logging.exception("Could not clean up uploaded profile picture.")

        if isinstance(error, HTTPException):
            raise
        raise HTTPException(
            status_code=502,
            detail="Unable to upload profile picture. Please try again.",
        )
