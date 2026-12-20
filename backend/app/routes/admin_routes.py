from typing import Annotated, TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import admin_controller
from app.core.dependencies import auth_deadline, get_current_admin, wake_queue_after_success
from app.database import get_db
from app.schemas.auth_schema import AdminIdentity, AdminLoginRequest, AdminSessionRequest, LogoutResponse, TokenResponse
from app.schemas.booking_dispute_schema import AdminBookingDispute, AdminDisputePage, DisputeStatus, ResolveBookingDispute
from app.schemas.booking_request_schema import BookingAccount, BookingError
from app.schemas.payment_schema import RefundRequest, RefundRequestPage, RefundStatus, ReviewRefundRequest
from app.services import refund_processing_service, refund_service


router = APIRouter(prefix="/api/admin", tags=["Administration"], responses={401: {"model": BookingError}})
auth_router = APIRouter(prefix="/auth", dependencies=[Depends(auth_deadline, scope="function")])
AdminSession = Annotated[dict, Depends(get_current_admin)]
SessionDb = Annotated[AsyncSession, Depends(get_db)]
BodyModel = TypeVar("BodyModel", bound=BaseModel)


def _document_body(model: type[BaseModel]) -> dict:
    return {"requestBody": {
        "required": True, "content": {"application/json": {"schema": model.model_json_schema()}},
    }}


async def _read_credentials(request: Request, model: type[BodyModel]) -> BodyModel:
    try:
        return model.model_validate_json(await request.body())
    except ValidationError:
        # Keep passwords and refresh tokens out of default validation responses.
        raise HTTPException(422, "Invalid authentication request.") from None


async def require_admin_account(user: AdminSession) -> BookingAccount:
    return BookingAccount(account_type=user["role"], account_id=user["user_id"])


AdminAccount = Annotated[BookingAccount, Depends(require_admin_account)]


@auth_router.post(
    "/login", response_model=TokenResponse, responses={422: {"model": BookingError}},
    openapi_extra=_document_body(AdminLoginRequest),
)
async def login(request: Request, db: SessionDb):
    return await admin_controller.login(await _read_credentials(request, AdminLoginRequest), db)


@auth_router.post(
    "/refresh", response_model=TokenResponse, responses={422: {"model": BookingError}},
    openapi_extra=_document_body(AdminSessionRequest),
)
async def refresh(request: Request, db: SessionDb):
    return await admin_controller.refresh(await _read_credentials(request, AdminSessionRequest), db)


@auth_router.post(
    "/logout", response_model=LogoutResponse, responses={422: {"model": BookingError}},
    openapi_extra=_document_body(AdminSessionRequest),
)
async def logout(request: Request, db: SessionDb):
    return await admin_controller.logout(await _read_credentials(request, AdminSessionRequest), db)


@auth_router.get("/me", response_model=AdminIdentity)
async def get_identity(user: AdminSession, db: SessionDb):
    return await admin_controller.get_identity(user, db)


router.include_router(auth_router)


@router.get(
    "/disputes", response_model=AdminDisputePage,
    summary="List disputes with unfiltered dashboard counts",
)
async def list_disputes(
    account: AdminAccount,
    status: DisputeStatus | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return await admin_controller.list_disputes(account, status, page, limit)


@router.get("/disputes/{dispute_id}", response_model=AdminBookingDispute, responses={404: {"model": BookingError}})
async def get_dispute(dispute_id: UUID, account: AdminAccount, request: Request):
    return await admin_controller.get_dispute(account, dispute_id, getattr(request.app.state, "supabase", None))


@router.patch(
    "/disputes/{dispute_id}/review", response_model=AdminBookingDispute,
    responses={404: {"model": BookingError}, 409: {"model": BookingError}},
)
async def start_review(dispute_id: UUID, account: AdminAccount, request: Request):
    return await admin_controller.start_review(account, dispute_id, getattr(request.app.state, "supabase", None))


@router.patch(
    "/disputes/{dispute_id}/resolve", dependencies=[Depends(wake_queue_after_success)], response_model=AdminBookingDispute,
    responses={404: {"model": BookingError}, 409: {"model": BookingError}},
    summary="Record the final settlement of a reviewed dispute",
)
async def resolve_dispute(dispute_id: UUID, account: AdminAccount, body: ResolveBookingDispute, request: Request):
    return await admin_controller.resolve_dispute(account, dispute_id, body, getattr(request.app.state, "supabase", None))


@router.get("/refund-requests", response_model=RefundRequestPage)
async def list_refund_requests(
    account: AdminAccount, db: SessionDb, status: RefundStatus | None = None,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return await refund_service.list_admin_requests(db, status, page, limit)


@router.patch("/refund-requests/{request_id}/review", response_model=RefundRequest)
async def review_refund_request(request_id: UUID, account: AdminAccount, body: ReviewRefundRequest, db: SessionDb):
    return await refund_service.review_request(db, request_id, account.account_id, body)


@router.post("/refund-requests/{request_id}/process", dependencies=[Depends(wake_queue_after_success)], response_model=RefundRequest)
async def process_refund_request(request_id: UUID, account: AdminAccount, db: SessionDb):
    return await refund_processing_service.process_request(db, request_id)
