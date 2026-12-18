import json
import logging
import re
from asyncio import CancelledError
from datetime import datetime
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile
from sqlalchemy import text

from app.schemas.booking_dispute_schema import DisputeStatus, ResolveBookingDispute, SubmitBookingDispute
from app.schemas.booking_request_schema import BookingAccount
from app.services.booking_request_service import booking_transaction
from app.services.otp_service import invalidate_booking_otp
from app.services.refund_service import queue_dispute_refund
from app.services.scheduling_service import clock, lock_booking, lock_booking_row, require_booking_access
from app.storage import MAX_PROBLEM_IMAGES, PROBLEM_IMAGE_BUCKET, sign_problem_image, validate_problem_images


logger = logging.getLogger(__name__)
OPEN_DISPUTE_STATUSES = ("pending", "under_review")


def _history(event: str, account: BookingAccount, now: datetime, **fields) -> str:
    return json.dumps([{
        "event": event, "at": now.isoformat(), "actor_role": account.account_type,
        "actor_id": str(account.account_id), **fields,
    }])


def _require_customer(account: BookingAccount) -> None:
    if account.account_type != "customer":
        raise HTTPException(403, "Only the booking customer can submit dispute evidence.")


async def submit_dispute(booking_id: UUID, account: BookingAccount, body: SubmitBookingDispute):
    _require_customer(account)
    async with booking_transaction(write=True) as connection:
        booking = await lock_booking(connection, booking_id, account)
        if booking["status"] != "awaiting_otp":
            raise HTTPException(409, "Disputes can only be opened while a booking is awaiting OTP verification.")
        now, _ = await clock(connection)
        result = await connection.execute(text("""
            INSERT INTO public.booking_disputes (
                booking_id, customer_id, provider_id, description, status, created_at, updated_at, history
            ) VALUES (
                :booking_id, :customer_id, :provider_id, :description, 'pending', :now, :now, CAST(:history AS jsonb)
            )
            ON CONFLICT (booking_id) WHERE status IN ('pending', 'under_review') DO NOTHING
            RETURNING *
        """), {
            "booking_id": booking_id, "customer_id": booking["customer_id"], "provider_id": booking["provider_id"],
            "description": body.description, "now": now, "history": _history("submitted", account, now, status="pending"),
        })
        dispute = result.mappings().one_or_none()
        if dispute is None:
            raise HTTPException(409, "This booking already has an unresolved dispute.")
        await invalidate_booking_otp(connection, booking_id, account, now)
    return await _detail(dispute, None)


async def _read_dispute(connection, booking_id: UUID, dispute_id: UUID):
    result = await connection.execute(text("""
        SELECT * FROM public.booking_disputes WHERE booking_id = :booking_id AND dispute_id = :dispute_id
    """), {"booking_id": booking_id, "dispute_id": dispute_id})
    dispute = result.mappings().one_or_none()
    if dispute is None:
        raise HTTPException(404, "Dispute not found.")
    return dispute


async def list_booking_disputes(booking_id: UUID, account: BookingAccount, supabase):
    async with booking_transaction() as connection:
        result = await connection.execute(text("""
            SELECT customer_id, provider_id FROM bookings WHERE booking_id = :booking_id
        """), {"booking_id": booking_id})
        require_booking_access(result.mappings().one_or_none(), account, hide_ownership=True)
        result = await connection.execute(text("""
            SELECT * FROM public.booking_disputes WHERE booking_id = :booking_id
            ORDER BY created_at DESC, dispute_id DESC
        """), {"booking_id": booking_id})
        disputes = result.mappings().all()
    bucket = await _private_image_bucket(supabase) if any(row["attachment_paths"] for row in disputes) else None
    return {"disputes": [await _detail(row, bucket) for row in disputes]}


async def _private_image_bucket(supabase):
    if supabase is None:
        return None
    try:
        bucket = await supabase.storage.get_bucket(PROBLEM_IMAGE_BUCKET)
        if bucket.public is False:
            return supabase.storage.from_(PROBLEM_IMAGE_BUCKET)
    except Exception as error:
        logger.warning("Dispute image bucket unavailable (%s)", type(error).__name__)
    return None


def _image_prefix(dispute) -> str:
    return f"disputes/{dispute['booking_id']}/{dispute['dispute_id']}/"


async def _detail(dispute, bucket):
    images = []
    prefix = _image_prefix(dispute)
    for path in dispute["attachment_paths"]:
        url = None
        if bucket is not None and path.startswith(prefix) and re.fullmatch(r"[0-9a-f]{32}\.(jpg|png|webp)", path[len(prefix):]):
            try:
                url = await sign_problem_image(bucket, path)
            except Exception as error:
                logger.warning("Unable to sign dispute image (%s)", type(error).__name__)
        images.append({"url": url})
    return {
        **{key: dispute[key] for key in (
            "dispute_id", "booking_id", "description", "status", "review_started_at",
            "resolution", "resolution_note", "resolved_at", "created_at", "updated_at",
        )},
        "attachments": images,
        "history": [{key: value for key, value in event.items() if key != "actor_id"} for event in dispute["history"]],
    }


async def _attachment_target(connection, booking_id, dispute_id, account, image_count):
    await lock_booking(connection, booking_id, account)
    dispute = await _read_dispute(connection, booking_id, dispute_id)
    if dispute["status"] not in OPEN_DISPUTE_STATUSES:
        raise HTTPException(409, "Images can only be added to an open dispute.")
    if len(dispute["attachment_paths"]) + image_count > MAX_PROBLEM_IMAGES:
        raise HTTPException(409, "A dispute can contain at most five images.")
    return dispute


async def _remove_images(bucket, paths):
    if not paths:
        return
    try:
        await bucket.remove(paths)
    except Exception as error:
        logger.warning("Unable to clean up dispute images (%s)", type(error).__name__)


async def _clean_unattached_images(bucket, booking_id, dispute_id, account, paths):
    # The commit may have succeeded even if the connection failed. Check the
    # committed row under the booking lock before deleting any uploaded object.
    try:
        async with booking_transaction(write=True) as connection:
            await lock_booking(connection, booking_id, account)
            dispute = await _read_dispute(connection, booking_id, dispute_id)
    except Exception as error:
        logger.warning("Unable to confirm dispute image references (%s)", type(error).__name__)
        return
    await _remove_images(bucket, [path for path in paths if path not in dispute["attachment_paths"]])


async def add_dispute_images(
    booking_id: UUID, dispute_id: UUID, account: BookingAccount, files: list[UploadFile], supabase,
):
    _require_customer(account)
    async with booking_transaction(write=True) as connection:
        dispute = await _attachment_target(connection, booking_id, dispute_id, account, len(files))
    images = await validate_problem_images(files)
    bucket = await _private_image_bucket(supabase)
    if bucket is None:
        raise HTTPException(503, "Private dispute image storage is unavailable.")
    paths = []
    try:
        for content, content_type, extension in images:
            path = f"{_image_prefix(dispute)}{uuid4().hex}.{extension}"
            paths.append(path)
            await bucket.upload(path, content, {"content-type": content_type, "upsert": "false"})
    except CancelledError:
        await _remove_images(bucket, paths)
        raise
    except Exception:
        await _remove_images(bucket, paths)
        raise HTTPException(502, "Unable to upload dispute images.") from None

    try:
        async with booking_transaction(write=True) as connection:
            await _attachment_target(connection, booking_id, dispute_id, account, len(paths))
            now, _ = await clock(connection)
            result = await connection.execute(text("""
                UPDATE public.booking_disputes
                SET attachment_paths = attachment_paths || CAST(:paths AS text[]),
                    history = history || CAST(:history AS jsonb)
                WHERE dispute_id = :dispute_id AND booking_id = :booking_id
                RETURNING *
            """), {
                "dispute_id": dispute_id, "booking_id": booking_id, "paths": paths,
                "history": _history("images_added", account, now, attachment_count=len(paths)),
            })
            updated = result.mappings().one()
    except (Exception, CancelledError):
        await _clean_unattached_images(bucket, booking_id, dispute_id, account, paths)
        raise
    return await _detail(updated, bucket)


def _require_admin(account: BookingAccount) -> None:
    if account.account_type != "admin":
        raise HTTPException(403, "Only administrators can review disputes.")


async def list_admin_disputes(account: BookingAccount, status: DisputeStatus | None, *, page: int, limit: int):
    _require_admin(account)
    if page < 1 or not 1 <= limit <= 100:
        raise HTTPException(422, "Use page >= 1 and a limit from 1 to 100.")
    async with booking_transaction() as connection:
        result = await connection.execute(text("""
            SELECT dispute_id, booking_id, customer_id, provider_id, status, resolution, created_at, updated_at
            FROM public.booking_disputes
            WHERE CAST(:status AS public.booking_dispute_status) IS NULL OR status = :status
            ORDER BY created_at DESC, dispute_id DESC LIMIT :limit OFFSET :offset
        """), {"status": status, "limit": limit + 1, "offset": min((page - 1) * limit, 2**63 - 1)})
        rows = result.mappings().all()
        counts = (await connection.execute(text("""
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE status = 'pending') AS pending,
                   COUNT(*) FILTER (WHERE status = 'under_review') AS under_review,
                   COUNT(*) FILTER (WHERE status = 'resolved') AS resolved,
                   COUNT(*) FILTER (WHERE status = 'rejected') AS rejected
            FROM public.booking_disputes
        """))).mappings().one()
    return {
        "disputes": [dict(row) for row in rows[:limit]], "page": page, "limit": limit,
        "has_more": len(rows) > limit, "counts": dict(counts),
    }


async def _admin_dispute_location(connection, dispute_id: UUID):
    result = await connection.execute(text("""
        SELECT booking_id, provider_id FROM public.booking_disputes WHERE dispute_id = :dispute_id
    """), {"dispute_id": dispute_id})
    location = result.mappings().one_or_none()
    if location is None:
        raise HTTPException(404, "Dispute not found.")
    return location


async def get_admin_dispute(account: BookingAccount, dispute_id: UUID, supabase):
    _require_admin(account)
    async with booking_transaction() as connection:
        location = await _admin_dispute_location(connection, dispute_id)
        dispute = await _read_dispute(connection, location["booking_id"], dispute_id)
    return await _admin_detail(dispute, supabase)


async def _admin_detail(dispute, supabase):
    bucket = await _private_image_bucket(supabase) if dispute["attachment_paths"] else None
    return {
        **await _detail(dispute, bucket),
        "customer_id": dispute["customer_id"], "provider_id": dispute["provider_id"],
        "reviewed_by_admin_id": dispute["reviewed_by_admin_id"], "history": dispute["history"],
    }


async def _lock_review_target(connection, dispute_id: UUID):
    location = await _admin_dispute_location(connection, dispute_id)
    await lock_booking_row(connection, location["booking_id"], location["provider_id"])
    return await _read_dispute(connection, location["booking_id"], dispute_id)


async def start_dispute_review(account: BookingAccount, dispute_id: UUID, supabase=None):
    _require_admin(account)
    async with booking_transaction(write=True) as connection:
        dispute = await _lock_review_target(connection, dispute_id)
        if dispute["status"] != "pending":
            raise HTTPException(409, "Only a pending dispute can be reviewed.")
        now, _ = await clock(connection)
        result = await connection.execute(text("""
            UPDATE public.booking_disputes
            SET status = 'under_review', reviewed_by_admin_id = :admin_id, review_started_at = :now,
                history = history || CAST(:history AS jsonb)
            WHERE dispute_id = :dispute_id
            RETURNING *
        """), {
            "admin_id": account.account_id, "dispute_id": dispute_id, "now": now,
            "history": _history("review_started", account, now, status="under_review"),
        })
        updated = result.mappings().one()
    return await _admin_detail(updated, supabase)


async def resolve_dispute(account: BookingAccount, dispute_id: UUID, body: ResolveBookingDispute, supabase=None):
    _require_admin(account)
    async with booking_transaction(write=True) as connection:
        dispute = await _lock_review_target(connection, dispute_id)
        if dispute["status"] != "under_review":
            raise HTTPException(409, "Start review before deciding a dispute.")
        now, _ = await clock(connection)
        status = "rejected" if body.resolution == "dismissed" else "resolved"
        result = await connection.execute(text("""
            UPDATE public.booking_disputes
            SET status = CAST(:status AS public.booking_dispute_status),
                resolution = CAST(:resolution AS public.booking_dispute_resolution),
                resolution_note = :note, resolved_at = :now,
                history = history || CAST(:history AS jsonb)
            WHERE dispute_id = :dispute_id
            RETURNING *
        """), {
            "dispute_id": dispute_id, "status": status, "resolution": body.resolution,
            "note": body.resolution_note, "now": now,
            "history": _history("review_decided", account, now, status=status, resolution=body.resolution),
        })
        updated = result.mappings().one()
        if body.resolution == "refund_referral":
            await queue_dispute_refund(connection, updated["booking_id"])
    return await _admin_detail(updated, supabase)
