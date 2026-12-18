from typing import Literal
from urllib.parse import quote

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ValidationError

from app.services.stripe_checkout_service import STRIPE_API_VERSION


REFUNDS_URL = "https://api.stripe.com/v1/refunds"
REFUND_EVENTS = {"refund.created", "refund.updated", "refund.failed"}


class StripeRefund(BaseModel):
    id: str
    status: Literal["pending", "requires_action", "succeeded", "failed", "canceled"]
    amount: int
    currency: str
    payment_intent: str
    metadata: dict[str, str]


def verify_refund(payload, attempt, error_status: int) -> StripeRefund:
    try:
        refund = StripeRefund.model_validate(payload)
    except ValidationError:
        raise HTTPException(error_status, "Stripe returned unexpected refund details.") from None
    if (
        # Stripe refund objects use the event envelope or authenticated key for mode.
        payload.get("livemode", False) is not False
        or not refund.id.startswith("re_")
        or attempt["stripe_refund_id"] not in (None, refund.id)
        or refund.payment_intent != attempt["original_payment_intent_id"]
        or refund.amount != attempt["amount_poisha"]
        or refund.currency != attempt["currency"]
        or refund.metadata.get("booking_id") != str(attempt["booking_id"])
        or refund.metadata.get("transaction_id") != str(attempt["id"])
        or refund.metadata.get("refund_request_id") != str(attempt["refund_request_id"])
    ):
        raise HTTPException(error_status, "Stripe refund did not match the saved refund attempt.")
    return refund


async def send_refund(key: str, attempt) -> StripeRefund:
    headers = {"Authorization": f"Bearer {key}", "Stripe-Version": STRIPE_API_VERSION}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            if attempt["stripe_refund_id"]:
                refund_id = quote(attempt["stripe_refund_id"], safe="")
                response = await client.get(f"{REFUNDS_URL}/{refund_id}", headers=headers)
            else:
                # Reuse the transaction ID until Stripe confirms the outcome of this attempt.
                headers["Idempotency-Key"] = str(attempt["id"])
                response = await client.post(REFUNDS_URL, headers=headers, data={
                    "payment_intent": attempt["original_payment_intent_id"],
                    "amount": attempt["amount_poisha"],
                    "metadata[booking_id]": str(attempt["booking_id"]),
                    "metadata[transaction_id]": str(attempt["id"]),
                    "metadata[refund_request_id]": str(attempt["refund_request_id"]),
                })
        payload = response.json()
    except (httpx.RequestError, ValueError):
        raise HTTPException(503, "Stripe could not confirm the refund. Retry processing shortly.") from None
    if not response.is_success:
        raise HTTPException(503, "Stripe could not confirm the refund. Retry processing shortly.")
    return verify_refund(payload, attempt, 502)
