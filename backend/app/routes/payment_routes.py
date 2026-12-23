from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user, wake_queue_after_success
from app.database import get_db
from app.schemas.payment_schema import (
    CancelCheckout, CheckoutSession, CheckoutSummary, CreateRefundRequest,
    PaymentTransactionPage, RefundRequest, RefundRequestPage,
)
from app.controllers import payment_controller as controller


router = APIRouter(prefix="/api/payments", tags=["Payments"])


async def require_customer_id(current_user: dict = Depends(get_current_user)) -> UUID:
    if current_user["role"] != "customer":
        raise HTTPException(403, "Only customers can manage their booking payments.")
    return current_user["user_id"]


@router.get(
    "/bookings/{booking_id}/summary",
    response_model=CheckoutSummary,
    summary="Get the signed-in customer's checkout summary",
)
async def get_checkout_summary(
    booking_id: UUID,
    customer_id: UUID = Depends(require_customer_id),
    db: AsyncSession = Depends(get_db),
):
    return await controller.get_checkout_summary(booking_id, customer_id, db)


@router.post(
    "/bookings/{booking_id}/checkout-session",
    response_model=CheckoutSession,
    summary="Open Stripe Sandbox Checkout after completion OTP verification",
)
async def start_checkout(
    booking_id: UUID,
    customer_id: UUID = Depends(require_customer_id),
    db: AsyncSession = Depends(get_db),
):
    return await controller.start_checkout(booking_id, customer_id, db)


@router.post("/bookings/{booking_id}/checkout-session/cancel", response_model=CheckoutSummary)
async def cancel_checkout(
    booking_id: UUID, body: CancelCheckout, customer_id: UUID = Depends(require_customer_id),
    db: AsyncSession = Depends(get_db),
):
    return await controller.cancel_checkout(booking_id, body, customer_id, db)


@router.post("/bookings/{booking_id}/checkout-session/check", response_model=CheckoutSummary)
async def check_checkout_status(
    booking_id: UUID, customer_id: UUID = Depends(require_customer_id), db: AsyncSession = Depends(get_db),
):
    return await controller.check_checkout_status(booking_id, customer_id, db)


@router.post("/stripe/webhook", dependencies=[Depends(wake_queue_after_success)], summary="Receive signed Stripe Sandbox payment events")
async def stripe_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    return await controller.stripe_webhook(await request.body(), request.headers.get("Stripe-Signature"), db)


@router.post("/bookings/{booking_id}/refund-requests", response_model=RefundRequest)
async def create_refund_request(
    booking_id: UUID, body: CreateRefundRequest, customer_id: UUID = Depends(require_customer_id),
    db: AsyncSession = Depends(get_db),
):
    return await controller.create_refund_request(booking_id, body, customer_id, db)


@router.get("/bookings/{booking_id}/refund-requests", response_model=RefundRequestPage)
async def list_customer_refund_requests(
    booking_id: UUID, customer_id: UUID = Depends(require_customer_id), db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=1, le=1_000_000), limit: int = Query(20, ge=1, le=100),
):
    return await controller.list_customer_refund_requests(booking_id, customer_id, db, page, limit)


@router.get("/transactions", response_model=PaymentTransactionPage)
async def list_transactions(
    account: dict = Depends(get_current_user), db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=1, le=1_000_000), limit: int = Query(20, ge=1, le=100),
):
    return await controller.list_transactions(account, db, page, limit)
