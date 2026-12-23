from fastapi import HTTPException, Response

from app.services import subscription_service, verification_service, verification_document_service


async def provider_status(db, provider_id):
    return await verification_service.status(db, provider_id)


async def apply(db, provider_id, storage, identity, certificate, trade_license):
    files = {"identity": identity, "certificate": certificate}
    if trade_license:
        files["trade_license"] = trade_license
    return await verification_service.submit(db, provider_id, files, storage)


async def document(db, storage, application_id, kind, account):
    if account["role"] not in ("provider", "admin"):
        raise HTTPException(403, "Verification document access denied.")
    owner = account["user_id"] if account["role"] == "provider" else None
    content, mime = await verification_document_service.read(db, storage, application_id, kind, provider_id=owner)
    return Response(content, media_type=mime, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    })


async def start_checkout(db, provider_id):
    return await subscription_service.start_checkout(db, provider_id)


async def check_checkout(db, provider_id, subscription_id):
    return await subscription_service.check_checkout(db, provider_id, subscription_id)


async def cancel_checkout(db, provider_id, subscription_id):
    return await subscription_service.cancel_checkout(db, provider_id, subscription_id)


async def applications(db, status, page, limit):
    return await verification_service.list_applications(db, status, page, limit)


async def details(db, application_id):
    return await verification_service.status(db, application_id=application_id)


async def decide(db, application_id, admin_id, decision):
    return await verification_service.decide(db, application_id, admin_id, decision)
