from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Query, Request, UploadFile, WebSocket
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import booking_request_controller as controller
from app.controllers import scheduling_controller
from app.core.dependencies import get_current_user, wake_queue_after_success
from app.database import get_db
from app.schemas.booking_dispute_schema import BookingDispute, BookingDisputes, SubmitBookingDispute, ComplaintDraft, DisputeText
from app.schemas.payment_schema import CheckoutSession
from app.schemas.booking_request_schema import (
    ActiveProviderBookingsResponse,
    BookingAccount,
    BookingCompletionStatus,
    BookingConflict,
    BookingDetails,
    BookingError,
    BookingHistoryResponse,
    BookingProgressSnapshot,
    BookingProgressUpdate,
    BookingRequestsResponse,
    BookingStatus,
    BookingStatusUpdate,
    BookingStatusUpdateWithReason,
    CancelBookingRequest,
    CancellationEligibility,
    CompletionOtpError,
    CompletionResendResponse,
    CustomerBookingsResponse,
    CustomerBookingNotificationsResponse,
    DeclineBookingRequest,
    ProviderBookingSummary,
    UpdateServiceProgressRequest,
    VerifyBookingOtpRequest,
)
from app.schemas.booking_schedule_schema import CalendarDate, ProviderSchedule, SlotAvailabilityUpdate

router = APIRouter(
    prefix="/api/booking-requests",
    tags=["Booking Request & Cancellation Management"],
    responses={
        401: {"model": BookingError, "description": "Missing or invalid authentication"},
        403: {"model": BookingError, "description": "Account cannot perform the operation"},
        500: {"model": BookingError, "description": "Unexpected booking operation error"},
    },
)

BOOKING_NOT_FOUND = {404: {"model": BookingError, "description": "Booking not found"}}
BOOKING_CONFLICT = {
    **BOOKING_NOT_FOUND,
    409: {"model": BookingError, "description": "Booking cannot make this transition"},
}

BookingId = Annotated[UUID, Path(description="UUID of the booking.")]
DisputeId = Annotated[UUID, Path(description="UUID of the booking dispute.")]


StatusFilter = Annotated[
    BookingStatus | None, Query(description="Omit to include every booking status.")
]
PageNumber = Annotated[int, Query(ge=1, description="Page number, starting at 1.")]
PageLimit = Annotated[int, Query(ge=1, le=100, description="Maximum bookings per page.")]


async def require_booking_account(
    current_user: dict = Depends(get_current_user),
) -> BookingAccount:
    return BookingAccount(
        account_type=current_user["role"],
        account_id=current_user["user_id"],
    )


AuthenticatedAccount = Annotated[BookingAccount, Depends(require_booking_account)]


@router.get(
    "/requests",
    response_model=BookingRequestsResponse,
    summary="List incoming booking requests",
    description="Requires an authenticated provider. Lists only their assigned bookings.",
)
async def get_booking_requests(
    account: AuthenticatedAccount,
    status: StatusFilter = None,
    page: PageNumber = 1,
    limit: PageLimit = 10,
):
    return await controller.get_booking_requests(account, status, page, limit)


@router.get(
    "/summary",
    response_model=ProviderBookingSummary,
    summary="Summarize assigned bookings",
    description="Requires an authenticated provider. Counts their bookings by status.",
)
async def get_booking_summary(account: AuthenticatedAccount):
    return await controller.get_booking_summary(account)


@router.get(
    "/my-bookings",
    response_model=CustomerBookingsResponse,
    summary="List the customer's bookings",
    description=(
        "Requires an authenticated customer. Lists their bookings with provider, "
        "services, agreed prices, and pagination."
    ),
)
async def get_my_bookings(
    account: AuthenticatedAccount,
    status: StatusFilter = None,
    page: PageNumber = 1,
    limit: PageLimit = 10,
):
    return await controller.get_my_bookings(account, status, page, limit)


@router.get(
    "/schedule",
    response_model=ProviderSchedule,
    summary="Get the authenticated provider's daily schedule",
)
async def get_provider_schedule(
    account: AuthenticatedAccount,
    day: Annotated[CalendarDate | None, Query(alias="date")] = None,
    db: AsyncSession = Depends(get_db),
):
    return await scheduling_controller.provider_schedule(db, account, day)


@router.put("/schedule/slots", status_code=204, summary="Change availability for one future provider slot")
async def update_schedule_slot(
    change: SlotAvailabilityUpdate,
    account: AuthenticatedAccount,
    db: AsyncSession = Depends(get_db),
):
    await scheduling_controller.update_schedule_slot(db, account, change)


@router.get(
    "/active",
    response_model=ActiveProviderBookingsResponse,
    summary="List the assigned provider's active bookings",
)
async def get_active_provider_bookings(account: AuthenticatedAccount, page: PageNumber = 1, limit: PageLimit = 10):
    return await controller.get_active_provider_bookings(account, page, limit)


@router.get(
    "/notifications",
    response_model=CustomerBookingNotificationsResponse,
    summary="List recent provider updates for the authenticated customer",
)
async def get_booking_notifications(account: AuthenticatedAccount, limit: PageLimit = 20):
    return await controller.get_customer_booking_notifications(account, limit)


@router.get(
    "/{booking_id}",
    response_model=BookingDetails,
    responses=BOOKING_NOT_FOUND,
    summary="Get booking details",
    description="Requires the authenticated booking owner or assigned provider.",
)
async def get_booking_details(booking_id: BookingId, account: AuthenticatedAccount):
    return await controller.get_booking_details(booking_id, account)


@router.get(
    "/{booking_id}/progress",
    response_model=BookingProgressSnapshot,
    responses=BOOKING_NOT_FOUND,
    summary="Get booking progress and activity",
)
async def get_booking_progress(booking_id: BookingId, account: AuthenticatedAccount):
    return await controller.get_booking_progress(booking_id, account)


@router.patch(
    "/{booking_id}/progress",
    response_model=BookingProgressUpdate,
    response_model_exclude_unset=True,
    responses={**BOOKING_CONFLICT, 503: {"model": BookingError}},
    summary="Advance service progress as the assigned provider",
)
async def update_booking_progress(booking_id: BookingId, body: UpdateServiceProgressRequest, account: AuthenticatedAccount):
    return await controller.update_booking_progress(booking_id, account, body.status)


@router.get(
    "/{booking_id}/completion",
    response_model=BookingCompletionStatus,
    responses=BOOKING_NOT_FOUND,
    summary="Get completion status as a booking participant",
)
async def get_completion_status(booking_id: BookingId, account: AuthenticatedAccount):
    return await controller.get_completion_status(booking_id, account)


@router.post(
    "/{booking_id}/completion/resend",
    response_model=CompletionResendResponse,
    responses={**BOOKING_CONFLICT, 429: {"model": CompletionOtpError}, 503: {"model": BookingError}},
    summary="Request another completion code as the assigned provider",
)
async def resend_completion_otp(booking_id: BookingId, account: AuthenticatedAccount):
    return await controller.resend_completion_otp(booking_id, account)


@router.post(
    "/{booking_id}/completion/verify",
    response_model=BookingStatusUpdate,
    responses={
        **BOOKING_CONFLICT,
        422: {"model": CompletionOtpError},
        429: {"model": CompletionOtpError},
        503: {"model": BookingError},
    },
    openapi_extra={
        "requestBody": {"required": True, "content": {
            "application/json": {"schema": VerifyBookingOtpRequest.model_json_schema()},
        }},
    },
    summary="Verify the completion code as the assigned provider",
)
async def verify_completion_otp(booking_id: BookingId, account: AuthenticatedAccount, request: Request):
    try:
        body = VerifyBookingOtpRequest.model_validate_json(await request.body())
    except ValidationError:
        # FastAPI's standard request-validation response includes the original input.
        raise HTTPException(422, "Enter a six-digit completion code.") from None
    return await controller.verify_completion_otp(booking_id, account, body.otp)


@router.post("/{booking_id}/dispute-intents", response_model=ComplaintDraft)
async def save_draft(booking_id: BookingId, account: AuthenticatedAccount, request: Request,
                     description: Annotated[DisputeText, Form()], files: list[UploadFile] | None = File(None)):
    return await controller.save_statement(booking_id, account, SubmitBookingDispute(description=description),
                                           files, getattr(request.app.state, "supabase", None))


@router.get("/{booking_id}/dispute-intents/current", response_model=ComplaintDraft | None)
async def read_draft(booking_id: BookingId, account: AuthenticatedAccount):
    return await controller.current_draft(booking_id, account)


@router.delete("/{booking_id}/dispute-intents/{intent_id}", response_model=ComplaintDraft | None)
async def discard_draft(booking_id: BookingId, intent_id: UUID, account: AuthenticatedAccount):
    return await controller.current_draft(booking_id, account, intent_id)


@router.post("/{booking_id}/dispute-intents/{intent_id}/checkout", response_model=CheckoutSession)
async def dispute_checkout(booking_id: BookingId, intent_id: UUID, account: AuthenticatedAccount,
                           db: AsyncSession = Depends(get_db)):
    return await controller.dispute_checkout(db, booking_id, account, intent_id)


@router.post("/{booking_id}/disputes/{dispute_id}/response", dependencies=[Depends(wake_queue_after_success)])
async def provider_response(booking_id: BookingId, dispute_id: DisputeId, account: AuthenticatedAccount, request: Request,
                            explanation: Annotated[DisputeText, Form()], files: list[UploadFile] | None = File(None)):
    return await controller.save_statement(booking_id, account, SubmitBookingDispute(description=explanation),
                                           files, getattr(request.app.state, "supabase", None), dispute_id)


@router.get(
    "/{booking_id}/disputes", response_model=BookingDisputes, response_model_exclude_unset=True, responses=BOOKING_NOT_FOUND,
    summary="Read dispute details and history as a booking participant",
)
async def get_booking_disputes(booking_id: BookingId, account: AuthenticatedAccount, request: Request):
    return await controller.get_booking_disputes(booking_id, account, getattr(request.app.state, "supabase", None))


@router.post(
    "/{booking_id}/disputes/{dispute_id}/attachments", response_model=BookingDispute,
    responses={
        **BOOKING_CONFLICT, 400: {"model": BookingError}, 502: {"model": BookingError}, 503: {"model": BookingError},
    },
    summary="Add images to an open dispute as the booking customer",
)
async def add_dispute_images(
    booking_id: BookingId, dispute_id: DisputeId, account: AuthenticatedAccount, request: Request,
    files: Annotated[list[UploadFile], File(description="Up to five JPEG, PNG, or WebP images per dispute, 5 MB each.")],
):
    return await controller.add_dispute_images(
        booking_id, dispute_id, account, files, getattr(request.app.state, "supabase", None),
    )


@router.websocket("/{booking_id}/progress/stream")
async def booking_progress_stream(websocket: WebSocket, booking_id: UUID):
    await controller.booking_progress_stream(websocket, booking_id)


@router.patch(
    "/{booking_id}/accept",
    response_model=BookingStatusUpdate,
    responses={
        **BOOKING_NOT_FOUND,
        409: {"model": BookingConflict, "description": "Invalid booking state or overlapping slots"},
    },
    summary="Accept a pending booking",
    description=(
        "Requires the assigned provider. Accepts a future booking whose reserved slots "
        "do not overlap another active booking."
    ),
)
async def accept_booking(booking_id: BookingId, account: AuthenticatedAccount):
    return await controller.accept_booking(booking_id, account)


@router.patch(
    "/{booking_id}/decline",
    response_model=BookingStatusUpdateWithReason,
    responses=BOOKING_CONFLICT,
    summary="Decline a pending booking",
    description="Requires the assigned provider and a non-empty decline reason.",
)
async def decline_booking(
    booking_id: BookingId, body: DeclineBookingRequest, account: AuthenticatedAccount
):
    return await controller.decline_booking(booking_id, account, body.reason)


@router.patch(
    "/{booking_id}/cancel",
    response_model=BookingStatusUpdateWithReason,
    responses=BOOKING_CONFLICT,
    summary="Cancel a pending or accepted booking",
    description=(
        "Requires the booking owner or assigned provider, a non-empty reason, "
        "and at least two hours before the appointment."
    ),
)
async def cancel_booking(
    booking_id: BookingId, body: CancelBookingRequest, account: AuthenticatedAccount
):
    return await controller.cancel_booking(booking_id, account, body.reason)


@router.get(
    "/{booking_id}/history",
    response_model=BookingHistoryResponse,
    responses=BOOKING_NOT_FOUND,
    summary="Get booking status history",
    description=(
        "Requires the authenticated booking owner or assigned provider. "
        "Returns recorded changes in chronological order."
    ),
)
async def get_booking_history(booking_id: BookingId, account: AuthenticatedAccount):
    return await controller.get_booking_history(booking_id, account)


@router.get(
    "/{booking_id}/cancellation-eligibility",
    response_model=CancellationEligibility,
    responses=BOOKING_NOT_FOUND,
    summary="Check booking cancellation eligibility",
    description=(
        "Requires the booking owner or assigned provider. Returns the current "
        "eligibility and notice period without changing the booking."
    ),
)
async def get_cancellation_eligibility(booking_id: BookingId, account: AuthenticatedAccount):
    return await controller.get_cancellation_eligibility(booking_id, account)
