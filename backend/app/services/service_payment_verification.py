from uuid import UUID


async def verify_service_payment(booking_id: UUID) -> bool | None:
    """Return the trusted payment result for a booking.

    True means successful payment was confirmed.
    False means the payment source was checked and the condition was unmet.
    None means verification is unavailable.
    """
    return None
