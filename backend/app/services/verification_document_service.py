"""Private, immutable evidence for manual provider review."""
import asyncio
import logging
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text

from app.storage import validate_problem_images, validate_still_image


BUCKET = "provider-verification"
DOCUMENTS = ("identity", "certificate", "trade_license")
TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
logger = logging.getLogger(__name__)


async def _bucket(supabase):
    try:
        info = await supabase.storage.get_bucket(BUCKET)
        if info.public is False:
            return supabase.storage.from_(BUCKET)
    except Exception as error:
        logger.warning("Verification bucket unavailable (%s)", type(error).__name__)
    raise HTTPException(503, "Private verification storage is unavailable.")


async def remove(bucket, paths):
    if paths:
        try:
            await bucket.remove(list(paths.values()))
        except Exception as error:
            logger.warning("Verification upload cleanup failed (%s)", type(error).__name__)


async def upload(supabase, application_id, files):
    images = await validate_problem_images(list(files.values()))
    for content, mime, _ in images:
        await asyncio.to_thread(validate_still_image, content, mime)

    bucket = await _bucket(supabase)
    paths = {}
    try:
        for kind, (content, mime, extension) in zip(files, images, strict=True):
            path = f"{application_id}/{uuid4().hex}.{extension}"
            paths[kind] = path
            await bucket.upload(path, content, {"content-type": mime, "upsert": "false"})
    except asyncio.CancelledError:
        await remove(bucket, paths)
        raise
    except Exception:
        await remove(bucket, paths)
        raise HTTPException(502, "Could not save verification documents.") from None
    return bucket, paths


async def read(db, supabase, application_id, kind, *, provider_id):
    # Only the admin controller passes None. Never accept an object path from a caller.
    async with db.begin():
        row = (await db.execute(text("""
            SELECT identity_path, certificate_path, trade_license_path
            FROM provider_verifications WHERE id=:id
              AND (CAST(:provider AS uuid) IS NULL OR provider_id=:provider)
        """), {"id": application_id, "provider": provider_id})).mappings().first()
    path = row[f"{kind}_path"] if row and kind in DOCUMENTS else None
    mime = TYPES.get(path.rsplit(".", 1)[-1]) if path else None
    if not mime or not path.startswith(f"{application_id}/") or path.count("/") != 1:
        raise HTTPException(404, "Document not found.")
    bucket = await _bucket(supabase)
    try:
        return await bucket.download(path), mime
    except Exception:
        raise HTTPException(502, "Could not retrieve verification document.") from None
