import base64
import json
import logging
import re
from asyncio import CancelledError, to_thread
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile
from sqlalchemy import text

from app.schemas.booking_dispute_schema import DisputeStatus, ResolveBookingDispute, SubmitBookingDispute
from app.schemas.booking_request_schema import BookingAccount
from app.database import AsyncSessionLocal
from app.services.booking_request_service import (
    booking_transaction, completion_dispute_state, completion_dispute_error, require_provider,
)
from app.services.refund_service import verified_payment_intent
from app.services.settlement_service import finalize_settlement
from app.services.scheduling_service import clock, lock_booking, lock_booking_row, require_booking_access
from app.storage import (
    MAX_PROBLEM_IMAGES, PROBLEM_IMAGE_BUCKET, sign_problem_image, validate_problem_images, validate_still_image,
)


logger = logging.getLogger(__name__)
OPEN_DISPUTE_STATUSES = ("pending", "under_review")


def _history(event: str, account: BookingAccount, now: datetime, **fields) -> str:
    return json.dumps([{
        "event": event, "at": now.isoformat(), "actor_role": account.account_type,
        "actor_id": str(account.account_id), **fields,
    }])


def require_customer(account: BookingAccount) -> None:
    if account.account_type != "customer":
        raise HTTPException(403, "Only the booking customer can submit dispute evidence.")


DRAFT_COLUMNS = "intent_id,status,description,expires_at,attachment_path IS NOT NULL AS attachment_path_present"


async def current_draft(booking_id, account, *, discard=None):
    require_customer(account)
    async with booking_transaction(write=True) as db:
        booking = await lock_booking(db, booking_id, account)
        await db.execute(text("""
            UPDATE booking_dispute_intents SET status=CASE WHEN intent_id=:discard THEN 'cancelled' ELSE 'expired' END,
                closed_at=clock_timestamp(), updated_at=clock_timestamp()
            WHERE booking_id=:booking AND status='draft'
              AND (intent_id=:discard OR expires_at<=clock_timestamp() OR :finished)
        """), {"booking": booking_id, "discard": discard, "finished": booking["status"] != "awaiting_otp"})
        return (await db.execute(text(f"""
            SELECT {DRAFT_COLUMNS} FROM booking_dispute_intents
            WHERE booking_id=:booking AND status IN ('draft','checkout_pending','reconciliation_required')
        """), {"booking": booking_id})).mappings().first()


async def _validate_submission(db, booking_id, account, dispute_id):
    booking = await lock_booking(db, booking_id, account)
    now, _ = await clock(db)
    if dispute_id:
        dispute = await _read_dispute(db, booking_id, dispute_id)
        if dispute["status"] != "awaiting_provider_response" or now >= dispute["created_at"] + timedelta(hours=48):
            raise HTTPException(409, "The response window has closed.")
    elif booking["status"] != "awaiting_otp" or completion_dispute_error(await completion_dispute_state(db, booking_id)):
        raise HTTPException(409, "This booking cannot accept a complaint.")
    return booking, now


async def save_statement(booking_id, account, body: SubmitBookingDispute, files, supabase, *, dispute_id=None):
    if dispute_id:
        require_provider(account)
    else:
        require_customer(account)
    if len(files) > 1:
        raise HTTPException(422, "Attach at most one image.")
    target = dispute_id or uuid4()
    bucket = path = None
    if files:
        async with booking_transaction(write=True) as db:
            await _validate_submission(db, booking_id, account, dispute_id)
        (content, kind, extension), = await validate_problem_images(files)
        await to_thread(validate_still_image, content, kind)
        bucket = await _private_image_bucket(supabase)
        if bucket is None:
            raise HTTPException(503, "Private image storage is unavailable.")
        folder = "provider-responses" if dispute_id else "disputes"
        path = f"{folder}/{booking_id}/{target}/{uuid4().hex}.{extension}"
        try:
            await bucket.upload(path, content, {"content-type": kind, "upsert": "false"})
        except Exception:
            raise HTTPException(502, "Unable to upload dispute image.") from None

    try:
        async with booking_transaction(write=True) as db:
            booking, now = await _validate_submission(db, booking_id, account, dispute_id)
            params = {"id": target, "booking": booking_id, "description": body.description, "path": path,
                      "customer": booking["customer_id"], "provider": booking["provider_id"], "now": now}
            if dispute_id:
                await db.execute(text("""
                    UPDATE booking_disputes SET provider_response=:description,provider_attachment_path=:path,
                        provider_responded_at=:now,status='pending',history=history || CAST(:history AS jsonb)
                    WHERE dispute_id=:id
                """), {**params, "history": _history("responded", account, now, status="pending")})
                await db.execute(text("""
                    INSERT INTO dispute_notifications(dispute_id,event,recipient) VALUES (:id,'responded','customer')
                """), params)
                return {"status": "pending"}
            await db.execute(text("""
                UPDATE booking_dispute_intents SET status='expired',closed_at=:now,updated_at=:now
                WHERE booking_id=:booking AND status='draft' AND expires_at<=:now
            """), params)
            row = (await db.execute(text(f"""
                INSERT INTO booking_dispute_intents(intent_id,booking_id,customer_id,provider_id,description,attachment_path)
                VALUES (:id,:booking,:customer,:provider,:description,:path) ON CONFLICT DO NOTHING
                RETURNING {DRAFT_COLUMNS}
            """), params)).mappings().first()
            if not row:
                raise HTTPException(409, "An active complaint already exists.")
            return row
    except (Exception, CancelledError):
        if path:
            async with booking_transaction(write=True) as db:
                await lock_booking(db, booking_id, account)
                attached = await db.scalar(text("""
                    SELECT EXISTS(SELECT FROM booking_disputes WHERE dispute_id=:id AND provider_attachment_path=:path)
                        OR EXISTS(SELECT FROM booking_dispute_intents WHERE intent_id=:id AND attachment_path=:path)
                """), {"id": target, "path": path})
            if not attached:
                await _remove_images(bucket, [path])
        raise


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
            SELECT d.*, r.status AS refund_status,r.amount_poisha AS refund_amount_poisha
            FROM public.booking_disputes d LEFT JOIN refund_requests r USING(dispute_id) WHERE d.booking_id = :booking_id
            ORDER BY created_at DESC, dispute_id DESC
        """), {"booking_id": booking_id})
        disputes = result.mappings().all()
    privileged = account.account_type == "provider"
    has_images = any(row["attachment_paths"] or (privileged and row.get("provider_attachment_path")) for row in disputes)
    bucket = await _private_image_bucket(supabase) if has_images else None
    return {"disputes": [await _detail(row, bucket, privileged=privileged) for row in disputes]}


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


async def _detail(dispute, bucket, *, privileged=False):
    extra = {}
    if dispute.get("intent_id"):
        extra.update(response_deadline=dispute["created_at"] + timedelta(hours=48),
                     provider_responded_at=dispute["provider_responded_at"], decided_at=dispute["decided_at"],
                     refund_status=dispute.get("refund_status"), refund_amount_poisha=dispute.get("refund_amount_poisha"))
        if privileged:
            extra["provider_response"] = dispute["provider_response"]
            path = dispute["provider_attachment_path"]
            prefix = f"provider-responses/{dispute['booking_id']}/{dispute['dispute_id']}/"
            if path and path.startswith(prefix) and re.fullmatch(r"[0-9a-f]{32}\.(jpg|png|webp)", path[len(prefix):]):
                # Never issue a bearer URL for confidential evidence.
                url = None
                try:
                    data = await bucket.download(path)
                    kind = path.rsplit(".", 1)[1].replace("jpg", "jpeg")
                    url = f"data:image/{kind};base64," + base64.b64encode(data).decode("ascii")
                except Exception as error:
                    logger.warning("Private evidence unavailable (%s)", type(error).__name__)
                extra["provider_attachments"] = [{"url": url}]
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
        "attachments": images, **extra,
        "history": [{key: value for key, value in event.items() if key != "actor_id"} for event in dispute["history"]],
    }


async def _attachment_target(connection, booking_id, dispute_id, account, image_count):
    await lock_booking(connection, booking_id, account)
    dispute = await _read_dispute(connection, booking_id, dispute_id)
    if dispute.get("intent_id") or dispute["status"] not in OPEN_DISPUTE_STATUSES:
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
    require_customer(account)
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
                   COUNT(*) FILTER (WHERE status='awaiting_provider_response') AS awaiting_provider_response,
                   COUNT(*) FILTER (WHERE status='refund_pending') AS refund_pending,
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


async def _read_admin_dispute(connection, dispute_id):
    # Read the settlement and its refund from the same database snapshot.
    result = await connection.execute(text("""
        SELECT d.*, p.total_amount_poisha, p.service_subtotal_poisha -
            round(p.service_subtotal_poisha::numeric*p.commission_bps/10000)::bigint AS partial_limit_poisha,
            r.id AS refund_request_id, r.status AS refund_status, r.amount_poisha AS refund_amount_poisha
        FROM public.booking_disputes d
        LEFT JOIN payments p ON p.id=d.payment_id
        LEFT JOIN refund_requests r ON r.dispute_id=d.dispute_id AND r.payment_id=p.id
        WHERE d.dispute_id=:id
    """), {"id": dispute_id})
    dispute = result.mappings().one_or_none()
    if dispute is None:
        raise HTTPException(404, "Dispute not found.")
    return dispute


async def get_admin_dispute(account: BookingAccount, dispute_id: UUID, supabase):
    _require_admin(account)
    async with booking_transaction() as connection:
        dispute = await _read_admin_dispute(connection, dispute_id)
    return await _admin_detail(dispute, supabase)


async def _admin_detail(dispute, supabase):
    details = {key: dispute[key] for key in ("total_amount_poisha", "partial_limit_poisha", "refund_request_id")}
    bucket = await _private_image_bucket(supabase) if dispute["attachment_paths"] or dispute.get("provider_attachment_path") else None
    return {
        **await _detail(dispute, bucket, privileged=True), **details,
        "decided_by_admin_id": dispute.get("decided_by_admin_id"),
        "customer_id": dispute["customer_id"], "provider_id": dispute["provider_id"],
        "reviewed_by_admin_id": dispute["reviewed_by_admin_id"], "history": dispute["history"],
    }


async def _lock_review_target(connection, dispute_id: UUID):
    location = await _admin_dispute_location(connection, dispute_id)
    await lock_booking_row(connection, location["booking_id"], location["provider_id"])
    return await _read_admin_dispute(connection, dispute_id)


async def start_dispute_review(account: BookingAccount, dispute_id: UUID, supabase=None):
    _require_admin(account)
    async with booking_transaction(write=True) as connection:
        dispute = await _lock_review_target(connection, dispute_id)
        now, _ = await clock(connection)
        elapsed = (dispute["status"] == "awaiting_provider_response"
                   and now >= dispute["created_at"] + timedelta(hours=48))
        if not dispute.get("intent_id") or not (dispute["status"] == "pending" or elapsed):
            raise HTTPException(409, "Review requires a paid complaint and a response or an expired response window.")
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
    return await _admin_detail({**dispute, **updated}, supabase)


async def resolve_dispute(account: BookingAccount, dispute_id: UUID, body: ResolveBookingDispute, supabase=None):
    _require_admin(account)
    async with booking_transaction(write=True) as connection:
        dispute = await _lock_review_target(connection, dispute_id)
        if dispute["status"] != "under_review":
            raise HTTPException(409, "Start review before deciding a dispute.")
        now, _ = await clock(connection)
        payment_id = dispute["payment_id"]
        if not payment_id or not await verified_payment_intent(connection, payment_id):
            raise HTTPException(409, "Settlement requires a confirmed payment.")
        if body.amount_poisha and (body.amount_poisha > dispute["partial_limit_poisha"]
                                   or body.amount_poisha >= dispute["total_amount_poisha"]):
            raise HTTPException(422, "Partial refund exceeds the original provider net or reaches the full payment.")
        refund = body.resolution != "no_refund"
        status = "refund_pending" if refund else "resolved"
        await connection.execute(text("""
            UPDATE booking_disputes SET status=CAST(:status AS booking_dispute_status),
                resolution=CAST(:resolution AS booking_dispute_resolution),resolution_note=:note,
                resolved_at=:resolved,decided_at=:now,decided_by_admin_id=:admin,
                history=history || CAST(:history AS jsonb)
            WHERE dispute_id=:id
        """), {"id": dispute_id, "status": status, "resolution": body.resolution, "note": body.resolution_note,
               "now": now, "resolved": None if refund else now, "admin": account.account_id,
               "history": _history("review_decided", account, now, status=status, resolution=body.resolution)})
        if refund:
            request_id = await connection.scalar(text("""
                INSERT INTO refund_requests(payment_id,customer_id,dispute_id,reason,amount_poisha,status,
                    reviewed_by,reviewed_by_admin_id,reviewed_at)
                VALUES (:payment,:customer,:id,:reason,:amount,'approved',:reviewer,:admin,:now) RETURNING id
            """), {"payment": payment_id, "customer": dispute["customer_id"], "id": dispute_id,
                   "reason": body.resolution_note, "amount": body.amount_poisha or dispute["total_amount_poisha"],
                   "reviewer": str(account.account_id), "admin": account.account_id, "now": now})
        else:
            await finalize_settlement(connection, dispute_id)

    if refund:
        from app.services.refund_processing_service import process_request
        try:
            async with AsyncSessionLocal() as db:
                await process_request(db, request_id)
        except HTTPException as error:
            logger.warning("Refund %s awaits recovery (%s)", request_id, error.status_code)
    return await get_admin_dispute(account, dispute_id, supabase)
