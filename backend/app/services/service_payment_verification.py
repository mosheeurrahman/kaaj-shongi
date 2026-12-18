from uuid import UUID


# Require payment here once verify_service_payment reads the authoritative source.
REQUIRE_SERVICE_PAYMENT = False


async def service_payment_restriction(booking_id: UUID, *, starting: bool = False) -> str | None:
    """Return a service eligibility restriction without changing the payment state."""
    if not REQUIRE_SERVICE_PAYMENT:
        return None
    verified = await verify_service_payment(booking_id)
    if verified is None:
        return "Payment verification is currently unavailable."
    if verified is not True:
        if starting:
            return "Successful payment is required before starting the service."
        return "Successful payment is required for booking completion."
    return None


async def verify_service_payment(booking_id: UUID) -> bool | None:
    """Return the trusted payment result for a booking.

    True means successful payment was confirmed.
    False means the payment source was checked and the condition was unmet.
    None means verification is unavailable.
    """
    return None
