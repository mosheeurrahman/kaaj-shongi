from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import verification_controller as controller
from app.core.dependencies import get_current_admin, get_current_user
from app.database import get_db
from app.schemas.verification_schema import ApplicationStatus, DocumentKind, VerificationDecision


router = APIRouter(tags=["Provider verification"])
provider = APIRouter(prefix="/api/provider/verification")
admin = APIRouter(prefix="/api/admin/verifications")


async def require_provider(user: dict = Depends(get_current_user)):
    if user["role"] != "provider":
        raise HTTPException(403, "Only providers can manage their verification.")
    return user


Provider = Annotated[dict, Depends(require_provider)]
Admin = Annotated[dict, Depends(get_current_admin)]
Session = Annotated[AsyncSession, Depends(get_db)]


@provider.get("")
async def verification_status(db: Session, account: Provider):
    return await controller.provider_status(db, account["user_id"])


@provider.post("/applications", status_code=201)
async def apply(request: Request, db: Session, account: Provider, identity: UploadFile,
                certificate: UploadFile, trade_license: UploadFile | None = None):
    form = await request.form()
    if len(form.multi_items()) != (3 if trade_license else 2):
        raise HTTPException(400, "Submit one file per document type.")
    return await controller.apply(db, account["user_id"], request.app.state.supabase, identity, certificate, trade_license)


@provider.get("/applications/{application_id}/documents/{kind}")
async def provider_document(request: Request, application_id: UUID, kind: DocumentKind, db: Session, account: Provider):
    return await controller.document(db, request.app.state.supabase, application_id, kind, account)


@provider.post("/subscriptions/checkout")
async def start_checkout(db: Session, account: Provider):
    return await controller.start_checkout(db, account["user_id"])


@provider.post("/subscriptions/{subscription_id}/check")
async def check_checkout(subscription_id: UUID, db: Session, account: Provider):
    return await controller.check_checkout(db, account["user_id"], subscription_id)


@provider.post("/subscriptions/{subscription_id}/cancel")
async def cancel_checkout(subscription_id: UUID, db: Session, account: Provider):
    return await controller.cancel_checkout(db, account["user_id"], subscription_id)


@admin.get("")
async def list_applications(db: Session, account: Admin, status: ApplicationStatus | None = None,
                            page: int = Query(1, ge=1, le=1_000_000), limit: int = Query(20, ge=1, le=100)):
    return await controller.applications(db, status, page, limit)


@admin.get("/{application_id}")
async def application_details(application_id: UUID, db: Session, account: Admin):
    return await controller.details(db, application_id)


@admin.get("/{application_id}/documents/{kind}")
async def admin_document(request: Request, application_id: UUID, kind: DocumentKind, db: Session, account: Admin):
    return await controller.document(db, request.app.state.supabase, application_id, kind, account)


@admin.patch("/{application_id}")
async def decide(application_id: UUID, decision: VerificationDecision, db: Session, account: Admin):
    return await controller.decide(db, application_id, account["user_id"], decision)


router.include_router(provider)
router.include_router(admin)
