import asyncio
import json
import logging
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text

from app.services import email_service, verification_document_service as documents
from app.services.scheduling_service import lock_provider


logger = logging.getLogger(__name__)
MIN_COMPLETED_JOBS = 5
MIN_AVERAGE_RATING = 4
PROFILE_FIELDS = ("name", "email", "phone_no", "address", "bio", "profile_pic_path")
DECISIONS = {"approve": "approved", "reject": "rejected", "revoke": "revoked"}


async def _profile(db, provider_id):
    result = await db.execute(text("""
        SELECT p.id, p.name, p.email, p.phone_no, p.address, p.bio, p.profile_pic_path,
               p.latitude, p.longitude, m.completed_jobs, m.average_rating, m.review_count,
               m.is_verified, m.valid_until
        FROM providers p
        JOIN provider_verification_metrics m ON m.provider_id = p.id
        WHERE p.id = :provider
    """), {"provider": provider_id})
    row = result.mappings().first()
    if not row:
        raise HTTPException(404, "Provider not found.")

    missing = [field for field in PROFILE_FIELDS if not (row[field] or "").strip()]
    eligible = (
        not missing
        and row["completed_jobs"] >= MIN_COMPLETED_JOBS
        and row["average_rating"] >= MIN_AVERAGE_RATING
    )
    fields = ("id", "name", "email", "phone_no", "address", "bio", "latitude", "longitude")
    return {
        "profile": {key: row[key] for key in fields},
        "eligibility": {
            "eligible": eligible,
            "completed_jobs": row["completed_jobs"],
            "average_rating": float(row["average_rating"]),
            "review_count": row["review_count"],
            "missing_fields": missing,
        },
        "is_verified": row["is_verified"],
        "valid_until": row["valid_until"],
    }


def _application_summary(row, *, include_admin: bool):
    """Expose document kinds without storage paths. Only the admin view includes reviewer IDs."""
    item = dict(row)
    item["documents"] = documents.DOCUMENTS if item.pop("has_license") else documents.DOCUMENTS[:2]
    if not include_admin:
        item["history"] = [
            {key: value for key, value in entry.items() if key != "admin_id"}
            for entry in item["history"]
        ]
    return item


async def status(db, provider_id=None, *, application_id=None):
    if application_id:
        provider_id = await _owner(db, application_id)
    data = await _profile(db, provider_id)
    rows = (await db.execute(text("""
        SELECT id,provider_id,status,submitted_at,reviewed_at,revoked_at,reason,eligibility,history,
               trade_license_path IS NOT NULL AS has_license
        FROM provider_verifications WHERE provider_id=:provider ORDER BY submitted_at DESC,id
    """), {"provider": provider_id})).mappings()
    applications = []
    for row in rows:
        item = _application_summary(row, include_admin=bool(application_id))
        if item["id"] == application_id:
            data["application"] = item
        applications.append(item)
    subscriptions = (await db.execute(text("""
        SELECT id,verification_id,status,amount_poisha,currency,created_at,paid_at,valid_from,valid_until,
               last_error,stripe_checkout_session_id,stripe_payment_intent_id,history
        FROM provider_subscriptions WHERE provider_id=:provider ORDER BY created_at DESC,id
    """), {"provider": provider_id})).mappings().all()
    return {**data, "applications": applications, "subscriptions": [dict(s) for s in subscriptions]}


async def _owner(db, application_id):
    provider_id = await db.scalar(text("SELECT provider_id FROM provider_verifications WHERE id=:id"),
                                  {"id": application_id})
    if not provider_id:
        raise HTTPException(404, "Application not found.")
    return provider_id


async def _notify(email, outcome, reason=None):
    subject = f"KaajShongi provider verification {outcome}"
    message = {
        "submitted": "Your application is awaiting administrator review.",
        "approved": "You may now pay for a 30-day verified badge. Renewal is manual.",
        "rejected": "Correct your application and submit it again for review.",
        "revoked": "Your public badge has been removed. Contact support about any outstanding payment.",
    }[outcome]
    if reason:
        message += f"\nAdministrator explanation: {reason}"
    try:
        await email_service.send_email(recipient_email=email, subject=subject, text_content=message)
    except Exception as error:
        logger.warning("Verification notification failed (%s)", type(error).__name__)


async def _require_eligible(db, provider_id):
    if await db.scalar(text("""
        SELECT id FROM provider_verifications WHERE provider_id=:provider AND status IN ('pending','approved')
    """), {"provider": provider_id}):
        raise HTTPException(409, "You already have a pending or approved application.")
    data = await _profile(db, provider_id)
    if not data["eligibility"]["eligible"]:
        raise HTTPException(409, "Complete the verification checklist before submitting.")
    return data


async def submit(db, provider_id, files, supabase):
    async with db.begin():
        await _require_eligible(db, provider_id)
    application_id = uuid4()
    bucket, paths = await documents.upload(supabase, application_id, files)
    try:
        # No storage I/O under database locks. Recheck eligibility after the uploads.
        async with db.begin():
            await lock_provider(db, provider_id)
            data = await _require_eligible(db, provider_id)
            await db.execute(text("""
                INSERT INTO provider_verifications(id,provider_id,identity_path,certificate_path,
                    trade_license_path,eligibility,history)
                VALUES (:id,:provider,:identity,:certificate,:license,CAST(:snapshot AS jsonb),
                    jsonb_build_array(jsonb_build_object('status','pending','at',clock_timestamp())))
            """), {"id": application_id, "provider": provider_id, "identity": paths["identity"],
                   "certificate": paths["certificate"], "license": paths.get("trade_license"),
                   "snapshot": json.dumps(data["eligibility"])})
    except (Exception, asyncio.CancelledError):
        # A connection loss during commit can leave a durable row. Never delete referenced evidence.
        try:
            async with db.begin():
                await lock_provider(db, provider_id)
                saved = await db.scalar(text("SELECT id FROM provider_verifications WHERE id=:id"), {"id": application_id})
            if not saved:
                await documents.remove(bucket, paths)
        except Exception as error:
            logger.warning("Unable to reconcile verification upload (%s)", type(error).__name__)
        raise
    await _notify(data["profile"]["email"], "submitted")
    return {"id": application_id, "status": "pending"}


async def list_applications(db, status, page, limit):
    counts = dict((await db.execute(text("""
        SELECT count(*) AS total, count(*) FILTER (WHERE status='pending') AS pending,
               count(*) FILTER (WHERE status='approved') AS approved,
               count(*) FILTER (WHERE status='rejected') AS rejected,
               count(*) FILTER (WHERE status='revoked') AS revoked FROM provider_verifications
    """))).mappings().one())
    rows = (await db.execute(text("""
        SELECT v.id,v.provider_id,p.name AS provider_name,v.status,v.submitted_at,m.is_verified,
               EXISTS (SELECT FROM provider_subscriptions s WHERE s.verification_id=v.id
                       AND s.status='review') AS payment_review
        FROM provider_verifications v JOIN providers p ON p.id=v.provider_id
        JOIN provider_verification_metrics m ON m.provider_id=p.id
        WHERE CAST(:status AS text) IS NULL OR v.status=:status
        ORDER BY v.submitted_at DESC,v.id LIMIT :limit OFFSET :offset
    """), {"status": status, "limit": limit+1, "offset": (page-1)*limit})).mappings().all()
    return {"items": [dict(row) for row in rows[:limit]], "counts": counts,
            "page": page, "limit": limit, "has_more": len(rows) > limit}


async def decide(db, application_id, admin_id, body):
    """Serialize decisions with subscriptions and notify only after a successful commit."""
    outcome = DECISIONS[body.decision]
    revoke = outcome == "revoked"
    async with db.begin():
        provider_id = await _owner(db, application_id)
        await lock_provider(db, provider_id)
        now = await db.scalar(text("SELECT clock_timestamp()"))
        history = [{"status": outcome, "at": now.isoformat(), "admin_id": str(admin_id), "reason": body.reason}]
        email = await db.scalar(text("""
            UPDATE provider_verifications SET status=:outcome,reason=:reason,
                reviewed_at=COALESCE(reviewed_at,:now), reviewed_by=COALESCE(reviewed_by,:admin),
                revoked_at=CASE WHEN :revoke THEN :now ELSE NULL END,
                revoked_by=CASE WHEN :revoke THEN :admin ELSE NULL END,
                history=history || CAST(:history AS jsonb)
            WHERE id = :id AND status = :expected
            RETURNING (SELECT email FROM providers WHERE id = :provider)
        """), {
            "provider": provider_id, "outcome": outcome, "reason": body.reason or None,
            "admin": admin_id, "id": application_id, "now": now, "revoke": revoke,
            "expected": "approved" if revoke else "pending", "history": json.dumps(history),
        })
        if email is None:
            raise HTTPException(409, "This application cannot receive that decision in its current state.")
    await _notify(email, outcome, body.reason)
    return {"id": application_id, "status": outcome}
