import logging
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text

from app.storage import PROBLEM_IMAGE_BUCKET, sign_problem_image, validate_problem_images


async def add_booking_attachments(supabase, booking_id, service_id, files, db, current_user):
    if current_user["role"] != "customer":
        raise HTTPException(403, "Only customers can upload problem images")

    validated_files = await validate_problem_images(files)
    bucket = supabase.storage.from_(PROBLEM_IMAGE_BUCKET)
    uploaded_paths = []

    try:
        async with db.begin():
            result = await db.execute(
                text("""
                    SELECT bi.id, b.status
                    FROM bookings b
                    JOIN booking_items bi ON b.booking_id = bi.booking_id
                    WHERE b.booking_id = :booking_id
                        AND b.customer_id = :customer_id
                        AND bi.service_id = :service_id
                    FOR UPDATE OF b, bi
                """),
                {
                    "booking_id": booking_id,
                    "customer_id": current_user["user_id"],
                    "service_id": service_id
                }
            )

            booking_item = result.mappings().one_or_none()

            if booking_item is None:
                raise HTTPException(404, "Booking or service not found")
            if booking_item["status"] != "pending":
                raise HTTPException(409, "Images can only be uploaded to pending bookings")

            booking_item_id = booking_item["id"]

            for content, content_type, extension in validated_files:
                path = f"{booking_id}/{service_id}/{uuid4().hex}.{extension}"

                await bucket.upload(
                    path,
                    content,
                    {
                        "content-type": content_type,
                        "upsert": "false"
                    }
                )

                uploaded_paths.append(path)

            for path in uploaded_paths:
                await db.execute(
                    text("""
                        UPDATE booking_items
                        SET attachment_paths = array_append(attachment_paths, :path)
                        WHERE id = :item_id
                    """),
                    {
                        "path": path,
                        "item_id": booking_item_id
                    }
                )

    except Exception:
        if uploaded_paths:
            try:
                await bucket.remove(uploaded_paths)
            except Exception:
                logging.exception("Failed to clean up uploaded images")

        raise

    return {
        "message": "Problem images uploaded successfully",
        "booking_id": booking_id,
        "service_id": service_id,
        "attachment_paths": uploaded_paths
    }


async def get_booking_attachments(supabase, booking_id, db, current_user):
    if current_user["role"] not in ("customer", "provider"):
        raise HTTPException(403, "Access denied")

    result = await db.execute(
        text("""
            SELECT bi.service_id, s.service_name, bi.attachment_paths
            FROM bookings b
            JOIN booking_items bi ON b.booking_id = bi.booking_id
            JOIN services s ON bi.service_id = s.service_id
            WHERE b.booking_id = :booking_id
              AND (
                  (CAST(:role AS TEXT) = 'customer' AND b.customer_id = :user_id)
                  OR
                  (CAST(:role AS TEXT) = 'provider' AND b.provider_id = :user_id)
              )
        """),
        {
            "booking_id": booking_id,
            "user_id": current_user["user_id"],
            "role": current_user["role"],
        },
    )

    items = result.mappings().all()

    if not items:
        raise HTTPException(404, "Booking not found")

    bucket = supabase.storage.from_(PROBLEM_IMAGE_BUCKET)

    services = []

    for item in items:
        images = []

        for path in item["attachment_paths"] or []:
            images.append({
                "path": path,
                "url": await sign_problem_image(bucket, path),
            })

        services.append({
            "service_id": item["service_id"],
            "service_name": item["service_name"],
            "images": images,
        })

    return {"services": services}
