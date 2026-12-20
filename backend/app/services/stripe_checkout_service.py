from typing import Literal
from urllib.parse import quote

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ValidationError

from app.config import settings
from app.schemas.payment_schema import CheckoutSummary


CHECKOUT_URL = "https://api.stripe.com/v1/checkout/sessions"
EVENTS_URL = "https://api.stripe.com/v1/events"
STRIPE_API_VERSION = "2026-11-18.endive"


class CheckoutRejected(Exception):
    """Stripe rejected the request before starting Checkout."""


class StripeSession(BaseModel):
    id: str
    url: str | None = None
    client_reference_id: str
    status: Literal["open", "complete", "expired"]
    payment_status: Literal["unpaid", "paid", "no_payment_required"]
    mode: Literal["payment"]
    livemode: Literal[False]
    currency: str
    amount_total: int
    payment_intent: str | None = None
    created: int | None = None


def sandbox_key() -> str:
    key = settings.stripe_secret_key.get_secret_value().strip()
    if not key.startswith(("sk_test_", "rk_test_")):
        raise HTTPException(503, "Stripe Sandbox is not configured.")
    return key


def checkout_form(summary: CheckoutSummary, attempt_id: str) -> dict:
    booking_id = str(summary.booking_id)
    booking_url = f"{settings.frontend_urls[0]}/customer/bookings/{booking_id}"
    form = {
        "mode": "payment",
        "allowed_payment_method_types[0]": "card",
        "adaptive_pricing[enabled]": "false",
        "automatic_tax[enabled]": "false",
        "success_url": f"{booking_url}?checkout=returned",
        "cancel_url": f"{booking_url}?checkout=cancelled",
        "client_reference_id": attempt_id,
        "metadata[booking_id]": booking_id,
        "metadata[transaction_id]": attempt_id,
        "payment_intent_data[metadata][booking_id]": booking_id,
        "payment_intent_data[metadata][transaction_id]": attempt_id,
    }
    items = [
        ("Service subtotal", summary.service_subtotal_poisha),
        ("Platform fee", summary.platform_fee_poisha),
        ("Tax", summary.tax_amount_poisha),
    ]
    line_number = 0
    for name, amount in items:
        if amount > 0:
            line = f"line_items[{line_number}]"
            form[f"{line}[quantity]"] = 1
            form[f"{line}[price_data][currency]"] = summary.currency
            form[f"{line}[price_data][unit_amount]"] = amount
            form[f"{line}[price_data][product_data][name]"] = name
            line_number += 1
    return form


async def open_checkout(key: str, summary: CheckoutSummary, attempt) -> StripeSession:
    attempt_id = str(attempt["id"])
    known_session_id = attempt["stripe_checkout_session_id"]
    headers = {"Authorization": f"Bearer {key}", "Stripe-Version": STRIPE_API_VERSION}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            if known_session_id:
                url = f"{CHECKOUT_URL}/{quote(known_session_id, safe='')}"
                response = await client.get(url, headers=headers)
            else:
                # Stripe can recognize a retry even if the first response was lost.
                headers["Idempotency-Key"] = attempt_id
                form = checkout_form(summary, attempt_id)
                if attempt.get("intent_id"):
                    form["metadata[checkout_purpose]"] = "dispute"
                    form["metadata[dispute_intent_id]"] = str(attempt["intent_id"])
                response = await client.post(CHECKOUT_URL, data=form, headers=headers)
        payload = response.json()
    except (httpx.RequestError, ValueError):
        raise HTTPException(503, "Stripe checkout could not be reached. Try again shortly.") from None

    if not response.is_success:
        stripe_error = {}
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            stripe_error = payload["error"]
        if (
            not known_session_id and response.status_code == 400
            and stripe_error.get("type") == "invalid_request_error"
            and stripe_error.get("code") != "idempotency_key_in_use"
        ):
            raise CheckoutRejected
        raise HTTPException(503, "Stripe checkout is temporarily unavailable. Try again shortly.")

    return verify_checkout_session(payload, summary, attempt)


def verify_checkout_session(payload, summary: CheckoutSummary, attempt) -> StripeSession:
    known_session_id = attempt["stripe_checkout_session_id"]
    try:
        session = StripeSession.model_validate(payload)
    except ValidationError:
        raise HTTPException(502, "Stripe returned an unexpected checkout response.") from None
    if (
        not session.id.startswith("cs_test_") or (known_session_id and session.id != known_session_id)
        or session.client_reference_id != str(attempt["id"]) or session.currency != summary.currency
        or session.amount_total != summary.total_amount_poisha
    ):
        raise HTTPException(502, "Stripe checkout did not match the saved payment attempt.")
    return session


async def expire_checkout(key: str, summary: CheckoutSummary, attempt) -> StripeSession:
    session_id = quote(attempt["stripe_checkout_session_id"], safe="")
    headers = {
        "Authorization": f"Bearer {key}", "Stripe-Version": STRIPE_API_VERSION,
        "Idempotency-Key": f"checkout-expire-{attempt['id']}",
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(f"{CHECKOUT_URL}/{session_id}/expire", headers=headers)
        if response.is_success:
            return verify_checkout_session(response.json(), summary, attempt)
    except (httpx.RequestError, ValueError):
        pass

    # Expiration can race payment or its webhook. Read Stripe's current state before releasing the attempt.
    return await open_checkout(key, summary, attempt)


async def find_checkout_completion_event(key: str, session: StripeSession) -> dict | None:
    # Look up the original Stripe event so recovery uses the same verification and history as a webhook.
    params = {"type": "checkout.session.completed", "limit": 100}
    if session.created is not None:
        params["created[gte]"] = session.created
    headers = {"Authorization": f"Bearer {key}", "Stripe-Version": STRIPE_API_VERSION}

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            # Bound work for one customer request. An older event can still be redelivered by Stripe.
            for _ in range(3):
                response = await client.get(EVENTS_URL, params=params, headers=headers)
                response.raise_for_status()
                page = response.json()
                if not isinstance(page, dict) or not isinstance(page.get("data"), list):
                    raise ValueError("Invalid Stripe event list")
                events = page["data"]
                for event in events:
                    if not isinstance(event, dict) or not isinstance(event.get("data"), dict):
                        continue
                    checkout = event["data"].get("object")
                    if isinstance(checkout, dict) and checkout.get("id") == session.id and checkout.get("payment_status") == "paid":
                        return event
                if not page.get("has_more") or not events:
                    return None
                cursor = events[-1]
                if not isinstance(cursor, dict) or not isinstance(cursor.get("id"), str):
                    raise ValueError("Invalid Stripe event cursor")
                params["starting_after"] = cursor["id"]
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "Stripe confirmation could not be checked. Try again shortly.") from None
    return None
