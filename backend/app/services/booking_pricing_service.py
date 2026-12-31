from decimal import Decimal, ROUND_HALF_UP


CENT = Decimal("0.01")
PLATFORM_RATE = Decimal("0.05")
TAX_RATE = Decimal("0.10")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def pricing(base_subtotal: Decimal, slot_count: int, *, platform_fee=None, tax_amount=None) -> dict:
    """Charge services and tax per slot, with one platform fee based on a single slot."""
    subtotal = money(base_subtotal * slot_count)
    platform_fee = money(base_subtotal * PLATFORM_RATE) if platform_fee is None else platform_fee
    tax_amount = money(subtotal * TAX_RATE) if tax_amount is None else tax_amount
    return {
        "slot_count": slot_count,
        "subtotal": subtotal,
        "platform_fee": platform_fee,
        "tax_amount": tax_amount,
        "final_total": subtotal + platform_fee + tax_amount,
    }


def booked_prices(services, booking) -> tuple[list[dict], dict]:
    slots = booking["slot_count"]
    items = [
        {**service, "service_total": money(Decimal(str(service["agreed_price"])) * slots)}
        for service in services
    ]
    base_subtotal = sum((Decimal(str(item["agreed_price"])) for item in items), Decimal("0.00"))
    amounts = pricing(base_subtotal, slots, platform_fee=booking["platform_fee"], tax_amount=booking["tax_amount"])
    return items, amounts
