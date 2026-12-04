from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

import jwt
from fastapi import HTTPException

from app.config import settings


CENT = Decimal("0.01")
MAX_STORED_FEE = Decimal("99999999.99")
QUOTE_PURPOSE = "booking_quote"


def booking_totals(
    subtotal: Decimal, platform_fee: Decimal, tax_amount: Decimal
) -> dict[str, Decimal]:
    return {
        "subtotal": subtotal,
        "platform_fee": platform_fee,
        "tax_amount": tax_amount,
        "total_amount": subtotal + platform_fee + tax_amount,
    }


def quote_totals(prices: list[Decimal]) -> dict[str, Decimal]:
    subtotal = sum(prices, Decimal("0.00"))
    platform_fee = (subtotal * Decimal("0.05")).quantize(CENT, rounding=ROUND_HALF_UP)
    tax_amount = (subtotal * Decimal("0.10")).quantize(CENT, rounding=ROUND_HALF_UP)
    if max(platform_fee, tax_amount) > MAX_STORED_FEE:
        raise HTTPException(422, "Booking fees exceed the supported amount")
    return booking_totals(subtotal, platform_fee, tax_amount)


def price_snapshot(services, totals: dict[str, Decimal]) -> dict:
    return {
        "provider_id": str(services[0]["provider_id"]),
        "service_prices": {str(row["service_id"]): format(row["price"], ".2f") for row in services},
        **{field: format(amount, ".2f") for field, amount in totals.items()},
    }


def issue_quote(snapshot: dict, user: dict) -> tuple[str, datetime]:
    expires_at = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(minutes=10)
    token = jwt.encode(
        {
            "type": QUOTE_PURPOSE,
            "sub": str(user["user_id"]),
            "sid": str(user["session_id"]),
            "exp": expires_at,
            "pricing": snapshot,
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return token, expires_at


def verify_quote(token: str, user: dict) -> dict:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["type", "sub", "sid", "exp", "pricing"]},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(409, "Booking quote expired") from None
    except jwt.InvalidTokenError:
        raise HTTPException(422, "Invalid booking quote") from None

    if claims["type"] != QUOTE_PURPOSE:
        raise HTTPException(422, "Invalid booking quote")
    if claims["sub"] != str(user["user_id"]) or claims["sid"] != str(user["session_id"]):
        raise HTTPException(403, "Booking quote belongs to another customer or session")
    return claims
