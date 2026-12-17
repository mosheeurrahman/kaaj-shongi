
import logging
from uuid import uuid4

from fastapi import HTTPException, Request, UploadFile
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.schemas.provider_profile_schema import ProviderProfileUpdate
from app.services.geocoding_service import geocode_address


MAX_PROFILE_IMAGE_SIZE = 5 * 1024 * 1024
PROFILE_IMAGE_BUCKET = "portfolio_image"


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
        # Find the currently logged-in provider.
        result = await db.execute(
            text("""
                SELECT address, latitude, longitude
                FROM providers
                WHERE id = :provider_id
            """),
            {"provider_id": provider_id},
        )

        existing_profile = result.mappings().one_or_none()

        if existing_profile is None:
            raise HTTPException(
                status_code=404,
                detail="Provider account not found.",
            )

        # Check whether another provider already uses this email.
        email_result = await db.execute(
            text("""
                SELECT id
                FROM providers
                WHERE LOWER(email) = LOWER(:email)
                  AND id != :provider_id
            """),
            {
                "email": str(data.email),
                "provider_id": provider_id,
            },
        )

        if email_result.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=409,
                detail="This email is already used by another provider.",
            )

        # Geocode only when the address changes.
        if data.address != existing_profile["address"]:
            location = await geocode_address(data.address)

            saved_address = location["formatted_address"]
            latitude = location["latitude"]
            longitude = location["longitude"]

        else:
            saved_address = existing_profile["address"]
            latitude = existing_profile["latitude"]
            longitude = existing_profile["longitude"]

        # Update only the logged-in provider's record.
        update_result = await db.execute(
            text("""
                UPDATE providers
                SET name = :name,
                    email = :email,
                    phone_no = :phone_no,
                    address = :address,
                    bio = :bio,
                    latitude = :latitude,
                    longitude = :longitude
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
                "address": saved_address,
                "bio": data.bio,
                "latitude": latitude,
                "longitude": longitude,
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
    request: Request,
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

    # Read and validate the image.
    content = await file.read(MAX_PROFILE_IMAGE_SIZE + 1)

    if not content or len(content) > MAX_PROFILE_IMAGE_SIZE:
        raise HTTPException(
            status_code=400,
            detail="Profile picture must be under 5 MB.",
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

    supabase = request.app.state.supabase
    bucket = supabase.storage.from_(PROFILE_IMAGE_BUCKET)

    path = (
        f"provider-profiles/{provider_id}/{uuid4().hex}.{extension}"
    )

    uploaded = False

    try:
        # Upload the new image to Supabase.
        await bucket.upload(
            path,
            content,
            {
                "content-type": content_type,
                "upsert": "false",
            },
        )

        uploaded = True

        # Get the previous profile picture path.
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

        # Save the new image path in the database.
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

        # Delete the old image only if it belongs to this
        # provider's profile-picture folder.
        if (
            old_path
            and old_path.startswith(
                f"provider-profiles/{provider_id}/"
            )
        ):
            try:
                await bucket.remove([old_path])

            except Exception:
                logging.exception(
                    "Could not delete the previous profile picture."
                )

        public_url = await bucket.get_public_url(path)

        return {
            "message": "Profile picture updated successfully.",
            "profile_pic_path": public_url,
        }

    except HTTPException:
        await db.rollback()

        if uploaded:
            try:
                await bucket.remove([path])

            except Exception:
                logging.exception(
                    "Could not clean up uploaded profile picture."
                )

        raise

    except Exception:
        await db.rollback()

        if uploaded:
            try:
                await bucket.remove([path])

            except Exception:
                logging.exception(
                    "Could not clean up uploaded profile picture."
                )

        raise HTTPException(
            status_code=502,
            detail="Unable to upload profile picture. Please try again.",
        )
