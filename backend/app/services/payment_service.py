from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.schemas.payment_schema import CheckoutSummary
from app.services.booking_pricing_service import pricing


STRIPE_RETRY_WINDOW = timedelta(hours=23, minutes=59)
# Use the payment snapshot, including its original commission rate, for both review and execution.
# The payment table must be aliased as p in both queries.
PARTIAL_REFUND_LIMIT_SQL = """(
    p.service_subtotal_poisha - round(p.service_subtotal_poisha::numeric * p.commission_bps / 10000)::bigint
)"""

CHECKOUT_WAITING_CONFIRMATION = "checkout_awaiting_confirmation"
CHECKOUT_REVIEW_MESSAGE = "This checkout needs review before another payment can be started."


async def get_checkout_summary(db: AsyncSession, booking_id: UUID, customer_id: UUID) -> CheckoutSummary:
    booking = await load_checkout_booking(db, booking_id, customer_id)
    return build_checkout_summary(booking)


async def list_transactions(db: AsyncSession, account: dict, page: int, limit: int):
    # Both roles see only transactions for bookings they participate in.
    result = await db.execute(text("""
        SELECT transactions.id, bookings.booking_id, transactions.refund_request_id, transactions.kind,
               transactions.status, payments.status AS payment_status, transactions.amount_poisha,
               EXISTS (SELECT FROM booking_dispute_intents i WHERE i.checkout_transaction_id=transactions.id)
                 OR EXISTS (SELECT FROM refund_requests r WHERE r.id=transactions.refund_request_id
                     AND r.dispute_id IS NOT NULL) AS dispute_related,
               transactions.currency, transactions.stripe_checkout_session_id,
               transactions.stripe_payment_intent_id, transactions.stripe_refund_id,
               transactions.last_error_message, transactions.created_at, transactions.updated_at,
               (SELECT count(*) FROM stripe_webhook_events
                WHERE checkout_attempt_id = transactions.id) AS card_failure_count
        FROM transactions
        JOIN payments ON payments.id = transactions.payment_id
        JOIN bookings ON bookings.booking_id = payments.booking_id
        WHERE (:role = 'customer' AND bookings.customer_id = :account_id)
           OR (:role = 'provider' AND bookings.provider_id = :account_id)
        ORDER BY transactions.created_at DESC, transactions.id DESC
        LIMIT :fetch_count OFFSET :offset
    """), {
        "role": account["role"], "account_id": account["user_id"],
        "fetch_count": limit + 1, "offset": (page - 1) * limit,
    })
    rows = result.mappings().all()
    return {"items": rows[:limit], "page": page, "limit": limit, "has_more": len(rows) > limit}


async def load_checkout_booking(db: AsyncConnection | AsyncSession, booking_id: UUID, customer_id: UUID):
    # Read the booking, its agreed prices, and its payment status in one snapshot.
    result = await db.execute(text("""
        SELECT bookings.booking_id, bookings.status AS booking_status,
               cardinality(bookings.slot_numbers) AS slot_count,
               bookings.platform_fee, bookings.tax_amount,
               COALESCE(items.base_subtotal, 0) AS base_subtotal,
               COALESCE(items.service_count, 0) AS service_count,
               COALESCE(payments.status, 'unpaid') AS payment_status,
               payments.id AS payment_id,
               intent.intent_id AS dispute_intent_id,
               payments.currency, payments.service_subtotal_poisha, payments.platform_fee_poisha,
               payments.tax_amount_poisha, payments.total_amount_poisha,
               completion_otp.verified_at AS completion_verified_at,
               CASE WHEN checkout.status = 'pending' THEN checkout.id END AS checkout_attempt_id,
               CASE WHEN checkout.status = 'pending' THEN checkout.created_at END AS checkout_attempt_created_at,
               CASE WHEN checkout.status = 'pending' THEN checkout.stripe_checkout_session_id END AS checkout_session_id,
               COALESCE(checkout.status = 'pending' AND checkout.last_error_code = :waiting_code, FALSE)
                   AS checkout_waiting_confirmation,
               checkout.checkout_cancel_requested_at,
               CASE WHEN checkout.last_error_code IN ('booking_changed_after_checkout', 'payment_before_otp')
                    THEN checkout.last_error_message END AS payment_review_reason
        FROM bookings
        LEFT JOIN (
            SELECT booking_id, SUM(agreed_price) AS base_subtotal, COUNT(*) AS service_count
            FROM booking_items
            WHERE booking_id = :booking_id
            GROUP BY booking_id
        ) AS items ON items.booking_id = bookings.booking_id
        LEFT JOIN public.otps AS completion_otp ON completion_otp.booking_id = bookings.booking_id
            AND completion_otp.type = 'booking_completion' AND completion_otp.status = 'verified'
        LEFT JOIN payments ON payments.booking_id = bookings.booking_id
        LEFT JOIN transactions AS checkout ON checkout.payment_id = payments.id
            AND checkout.kind = 'checkout' AND checkout.status IN ('pending', 'succeeded')
        LEFT JOIN booking_dispute_intents intent ON intent.checkout_transaction_id=checkout.id
        WHERE bookings.booking_id = :booking_id AND bookings.customer_id = :customer_id
    """), {"booking_id": booking_id, "customer_id": customer_id, "waiting_code": CHECKOUT_WAITING_CONFIRMATION})
    booking = result.mappings().one_or_none()
    if booking is None:
        raise HTTPException(404, "Booking not found.")
    return booking


def current_price_in_poisha(booking) -> dict[str, int]:
    amounts = pricing(
        booking["base_subtotal"], booking["slot_count"],
        platform_fee=booking["platform_fee"], tax_amount=booking["tax_amount"],
    )
    return {
        "service_subtotal_poisha": int(amounts["subtotal"] * 100),
        "platform_fee_poisha": int(amounts["platform_fee"] * 100),
        "tax_amount_poisha": int(amounts["tax_amount"] * 100),
        "total_amount_poisha": int(amounts["final_total"] * 100),
    }


def checkout_price_matches(booking, summary: CheckoutSummary) -> bool:
    for amount_name, amount in current_price_in_poisha(booking).items():
        if amount != getattr(summary, amount_name):
            return False
    return True


def booking_ready_for_payment(booking) -> bool:
    return booking["booking_status"] == "completed" and booking["completion_verified_at"] is not None


def build_checkout_summary(booking, *, dispute=False) -> CheckoutSummary:
    if booking["payment_status"] == "unpaid":
        currency = "bdt"
        amounts = current_price_in_poisha(booking)
    else:
        # Keep the original breakdown visible once a Checkout attempt has started.
        currency = booking["currency"]
        amounts = {
            "service_subtotal_poisha": booking["service_subtotal_poisha"],
            "platform_fee_poisha": booking["platform_fee_poisha"],
            "tax_amount_poisha": booking["tax_amount_poisha"],
            "total_amount_poisha": booking["total_amount_poisha"],
        }

    reason = checkout_blocked_reason(booking, amounts["total_amount_poisha"], dispute=dispute)
    if booking["payment_status"] == "paid" and booking["payment_review_reason"]:
        reason = booking["payment_review_reason"]
    return CheckoutSummary(
        booking_id=booking["booking_id"],
        booking_status=booking["booking_status"],
        payment_status=booking["payment_status"],
        currency=currency,
        can_checkout=reason is None,
        checkout_blocked_reason=reason,
        checkout_session_id=booking.get("checkout_session_id"),
        checkout_waiting_confirmation=booking.get("checkout_waiting_confirmation", False),
        **amounts,
    )


def stripe_retry_window_closed(created_at: datetime | None) -> bool:
    if created_at is None:
        return True
    # Stripe may discard a create request's idempotency key after 24 hours.
    return datetime.now(timezone.utc) - created_at >= STRIPE_RETRY_WINDOW


def checkout_blocked_reason(booking, total_poisha: int, *, dispute=False) -> str | None:
    if booking["payment_status"] == "paid":
        return "This booking has already been paid."
    if booking["payment_status"] in ("refunded", "partially_refunded"):
        return "This booking has been refunded."
    if not dispute and not booking_ready_for_payment(booking):
        return "Payment becomes available after the job is finished and the completion OTP is verified."
    if booking["payment_status"] == "pending":
        if booking.get("checkout_waiting_confirmation"):
            return "Checkout finished. Stripe payment confirmation is pending."
        if booking.get("checkout_cancel_requested_at") is not None:
            return "This Checkout Session is being cancelled."
        if not booking.get("checkout_session_id") and stripe_retry_window_closed(
            booking.get("checkout_attempt_created_at")
        ):
            return CHECKOUT_REVIEW_MESSAGE
    if booking["service_count"] == 0:
        return "This booking has no services to pay for."
    if total_poisha <= 0:
        return "This booking has no amount to pay."
    return None
