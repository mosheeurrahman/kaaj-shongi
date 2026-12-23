import hashlib
import json
from decimal import Decimal, InvalidOperation
from uuid import UUID

import jwt
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import text

from app.core.booking_schedule import appointment_start_sql
from app.core.security import create_booking_quote_token, decode_signed_claims
from app.schemas.booking_request_schema import BookingAccount
from app.services.booking_pricing_service import booked_prices, money, pricing
from app.services.booking_request_service import record_status
from app.services.calendar_sync_service import sync_booking_rescheduled
from app.services.scheduling_service import (
    clock,
    lock_booking,
    lock_provider,
    require_free_slots,
    require_reschedulable,
    validate_schedule,
    write_transaction,
)


def require_customer(user, action):
    if user["role"] != "customer":
        raise HTTPException(403, f"Only customers can {action}")


def distinct_services(ids):
    if len(ids) != len(set(ids)):
        raise HTTPException(400, "Duplicate services are not allowed")


async def available_services(db, ids, *, lock=False):
    result = await db.execute(text(f"""
        SELECT service_id, provider_id, service_name, price FROM services
        WHERE service_id = ANY(:ids) AND active = TRUE
        ORDER BY service_id {"FOR UPDATE" if lock else ""}
    """), {"ids": ids})
    found = {row["service_id"]: row for row in result.mappings()}
    if len(found) != len(ids):
        if lock:
            raise HTTPException(409, "One or more services are unavailable")
        raise HTTPException(404, "One or more services were not found or are inactive")
    return [found[service_id] for service_id in ids]


def quote_amounts(amounts):
    return {**amounts, "total_amount": amounts["final_total"]}


async def create_booking_quote(request, db, user):
    require_customer(user, "request booking quotes")
    ids = request.service_ids
    distinct_services(ids)
    services = await available_services(db, ids)
    providers = {service["provider_id"] for service in services}
    if len(providers) != 1:
        raise HTTPException(400, "All selected services must belong to the same provider")

    slot_count = len(request.slot_numbers) if request.slot_numbers else 1
    provider_id = providers.pop()
    if request.appointment_date is not None:
        if not request.slot_numbers:
            raise HTTPException(422, "Select appointment slots for the requested date.")
        _, local_now = await clock(db)
        validate_schedule(request.appointment_date, request.slot_numbers, local_now)
        await require_free_slots(db, provider_id, request.appointment_date, request.slot_numbers)
    items = []
    for service in services:
        price = money(service["price"])
        items.append({"service_id": service["service_id"], "service_name": service["service_name"],
                      "price": price, "service_total": price * slot_count})
    amounts = quote_amounts(pricing(sum((item["price"] for item in items), Decimal("0")), slot_count))
    claims = {
        "sub": str(user["user_id"]), "sid": str(user["session_id"]), "provider_id": str(provider_id),
        "services": [
            {"service_id": str(item["service_id"]), "service_name": item["service_name"],
             "price": str(item["price"])}
            for item in items
        ],
        **{key: str(amounts[key]) for key in ("subtotal", "platform_fee", "tax_amount", "total_amount")},
        "slot_count": slot_count,
    }
    quote_token, expires_at = create_booking_quote_token(claims)
    return {
        "quote_token": quote_token, "expires_at": expires_at, "provider_id": provider_id,
        "services": items, **amounts,
    }


def verify_quote(token, user, ids, slot_count):
    try:
        quote = decode_signed_claims(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(409, "Quotation expired. Please request a new quote.")
    except jwt.InvalidTokenError:
        raise HTTPException(400, "Invalid quotation token")
    if quote.get("type") != "booking_quote":
        raise HTTPException(400, "Invalid quotation token")
    if quote.get("sub") != str(user["user_id"]) or quote.get("sid") != str(user["session_id"]):
        raise HTTPException(403, "Quotation does not belong to your current session")
    if type(quote.get("slot_count")) is not int or quote["slot_count"] != slot_count:
        raise HTTPException(409, "Please request a quote for the selected number of slots.")

    try:
        provider_id = UUID(quote["provider_id"])
        items = quote["services"]
        if not isinstance(items, list) or not items:
            raise ValueError("Invalid quoted services")
        prices = {}
        for item in items:
            service_id = UUID(item["service_id"])
            price = Decimal(item["price"])
            if not price.is_finite() or price < 0 or service_id in prices:
                raise ValueError("Invalid quoted price")
            prices[service_id] = price
        amounts = quote_amounts(pricing(sum(prices.values(), Decimal("0")), slot_count))
        if any(Decimal(quote[key]) != amounts[key] for key in ("subtotal", "platform_fee", "tax_amount", "total_amount")):
            raise ValueError("Inconsistent quoted prices")
    except (KeyError, ValueError, TypeError, AttributeError, InvalidOperation) as error:
        raise HTTPException(400, "Quotation contains invalid data") from error
    if set(ids) != set(prices):
        raise HTTPException(409, "Selected services do not match the quotation")
    return provider_id, prices, amounts


def booking_fingerprint(request, user):
    payload = request.model_dump(mode="json")
    payload["services"].sort(key=lambda service: service["service_id"])
    fingerprint = {
        "customer_id": str(user["user_id"]), "session_id": str(user["session_id"]), "request": payload,
    }
    return hashlib.sha256(json.dumps(fingerprint, sort_keys=True, separators=(",", ":")).encode()).digest()


async def reserve_idempotency_key(db, customer_id, key, fingerprint):
    params = {"customer_id": customer_id, "key": key, "fingerprint": fingerprint}
    reserved = await db.scalar(text("""
        INSERT INTO booking_idempotency (customer_id, idempotency_key, request_fingerprint)
        VALUES (:customer_id, :key, :fingerprint)
        ON CONFLICT (customer_id, idempotency_key) DO NOTHING
        RETURNING customer_id
    """), params)
    if reserved is not None:
        return None
    result = await db.execute(text("""
        SELECT request_fingerprint, booking_id, response_body FROM booking_idempotency
        WHERE customer_id = :customer_id AND idempotency_key = :key FOR UPDATE
    """), params)
    previous = result.mappings().one_or_none()
    if previous is None:
        raise HTTPException(409, "Unable to retrieve the previous booking request")
    if bytes(previous["request_fingerprint"]) != fingerprint:
        raise HTTPException(409, "This Idempotency-Key was already used with a different request")
    if previous["booking_id"] is None or previous["response_body"] is None:
        raise HTTPException(409, "The previous booking request is incomplete")
    return previous["response_body"]


async def create_booking(request, idempotency_key, db, user):
    require_customer(user, "create bookings")
    key = idempotency_key.strip()
    address = request.service_address.strip()
    if not key:
        raise HTTPException(422, "Idempotency-Key cannot be empty")
    if not address:
        raise HTTPException(422, "Service address cannot be empty")
    ids = [item.service_id for item in request.services]
    distinct_services(ids)
    descriptions = {item.service_id: item.problem_description.strip() for item in request.services}
    if not all(descriptions.values()):
        raise HTTPException(422, "Problem descriptions cannot be empty")

    customer_id = user["user_id"]
    async with write_transaction(db):
        previous = await reserve_idempotency_key(db, customer_id, key, booking_fingerprint(request, user))
        if previous is not None:
            return previous
        provider_id, prices, amounts = verify_quote(request.quote_token, user, ids, len(request.slot_numbers))
        await lock_provider(db, provider_id)
        services = await available_services(db, ids, lock=True)
        if {service["provider_id"] for service in services} != {provider_id}:
            raise HTTPException(409, "Provider does not match the quotation")
        if any(money(service["price"]) != prices[service["service_id"]] for service in services):
            raise HTTPException(409, "Service price changed. Please request a new quotation.")
        instant, local_now = await clock(db)
        date, slots = request.appointment_date, request.slot_numbers
        validate_schedule(date, slots, local_now)
        await require_free_slots(db, provider_id, date, slots)
        result = await db.execute(text(f"""
            INSERT INTO bookings AS b (customer_id, provider_id, appointment_date, slot_numbers,
                                        service_address, platform_fee, tax_amount)
            VALUES (:customer, :provider, :day, CAST(:slots AS smallint[]), :address, :fee, :tax)
            RETURNING booking_id, {appointment_start_sql("b")} AS appointment_at
        """), {"customer": customer_id, "provider": provider_id, "day": date, "slots": slots,
               "address": address, "fee": amounts["platform_fee"], "tax": amounts["tax_amount"]})
        booking_id, appointment_at = result.one()

        items = []
        for service in services:
            service_id = service["service_id"]
            price = prices[service_id]
            await db.execute(text("""
                INSERT INTO booking_items (booking_id, service_id, agreed_price, problem_description)
                VALUES (:booking_id, :service_id, :price, :description)
            """), {"booking_id": booking_id, "service_id": service_id, "price": price,
                   "description": descriptions[service_id]})
            items.append({"service_id": service_id, "service_name": service["service_name"],
                          "agreed_price": price, "service_total": price * len(slots)})
        await record_status(db, booking_id, "pending", "customer", changed_at=instant, actor_id=customer_id)
        response = jsonable_encoder({
            "message": "Booking created successfully", "booking_id": booking_id, "provider_id": provider_id,
            "appointment_date": date, "slot_numbers": slots, "appointment_at": appointment_at,
            "services": items, "status": "pending", **amounts,
        })
        await db.execute(text("""
            UPDATE booking_idempotency SET booking_id = :booking_id, response_body = CAST(:body AS jsonb)
            WHERE customer_id = :customer_id AND idempotency_key = :key
        """), {"booking_id": booking_id, "body": json.dumps(response), "customer_id": customer_id, "key": key})
        return response


async def load_items(db, booking_id, *, include_details=False):
    details = ", bi.problem_description, bi.attachment_paths" if include_details else ""
    result = await db.execute(text(f"""
        SELECT bi.service_id, s.service_name, bi.agreed_price {details}
        FROM booking_items bi JOIN services s ON s.service_id = bi.service_id
        WHERE bi.booking_id = :id ORDER BY bi.id
    """), {"id": booking_id})
    return result.mappings().all()


async def estimate_booking(request, db, user):
    require_customer(user, "estimate their bookings")
    result = await db.execute(text("""
        SELECT booking_id, platform_fee, tax_amount, appointment_date, slot_numbers,
               cardinality(slot_numbers) AS slot_count
        FROM bookings WHERE booking_id = :id AND customer_id = :customer
    """), {"id": request.booking_id, "customer": user["user_id"]})
    booking = result.mappings().one_or_none()
    if booking is None:
        raise HTTPException(404, "Booking not found")
    items = await load_items(db, request.booking_id)
    if not items:
        raise HTTPException(400, "No services found in this booking")
    items, amounts = booked_prices(items, booking)
    return {
        "booking_id": request.booking_id, "appointment_date": booking["appointment_date"],
        "slot_numbers": booking["slot_numbers"], "services": items, **quote_amounts(amounts),
    }


async def get_booking_details(booking_id, db, user):
    if user["role"] not in ("customer", "provider"):
        raise HTTPException(403, "Access denied")
    result = await db.execute(text(f"""
        SELECT b.booking_id, b.customer_id, c.name AS customer_name,
               b.provider_id, p.name AS provider_name, {appointment_start_sql("b")} AS appointment_at,
               b.appointment_date, b.slot_numbers, cardinality(b.slot_numbers) AS slot_count,
               b.schedule_history, b.service_address, b.platform_fee, b.tax_amount, b.status, b.created_at
        FROM bookings b JOIN customers c ON b.customer_id = c.id JOIN providers p ON b.provider_id = p.id
        WHERE b.booking_id = :id
          AND ((:role = 'customer' AND b.customer_id = :user_id)
               OR (:role = 'provider' AND b.provider_id = :user_id))
    """), {"id": booking_id, "role": user["role"], "user_id": user["user_id"]})
    booking = result.mappings().one_or_none()
    if booking is None:
        raise HTTPException(404, "Booking not found")
    services, amounts = booked_prices(await load_items(db, booking_id, include_details=True), booking)
    history = await db.execute(text("""
        SELECT status, changed_by_customer, changed_at, reason,
               CASE WHEN admin_id IS NOT NULL THEN 'admin' WHEN changed_by_customer THEN 'customer'
                    ELSE 'provider' END AS changed_by
        FROM booking_status_history WHERE booking_id = :id ORDER BY changed_at, transition_order
    """), {"id": booking_id})
    return {
        "booking": dict(booking), "services": services, "status_history": [dict(row) for row in history.mappings()],
        **quote_amounts(amounts),
    }


async def get_customer_bookings(db, user):
    require_customer(user, "view their bookings")
    result = await db.execute(text(f"""
        SELECT b.booking_id, b.provider_id, p.name AS provider_name,
               {appointment_start_sql("b")} AS appointment_at,
               b.appointment_date, b.slot_numbers, cardinality(b.slot_numbers) AS slot_count,
               b.service_address, b.platform_fee, b.tax_amount, b.status, b.created_at,
               bi.service_id, s.service_name, bi.agreed_price, bi.problem_description, bi.attachment_paths
        FROM bookings b JOIN providers p ON b.provider_id = p.id
        LEFT JOIN booking_items bi ON b.booking_id = bi.booking_id
        LEFT JOIN services s ON bi.service_id = s.service_id
        WHERE b.customer_id = :customer ORDER BY b.created_at DESC, bi.id
    """), {"customer": user["user_id"]})
    bookings = {}
    booking_fields = (
        "booking_id", "provider_id", "provider_name", "appointment_at", "appointment_date", "slot_numbers",
        "slot_count", "service_address", "platform_fee", "tax_amount", "status", "created_at",
    )
    service_fields = ("service_id", "service_name", "agreed_price", "problem_description", "attachment_paths")
    for row in result.mappings():
        booking = bookings.get(row["booking_id"])
        if booking is None:
            booking = {field: row[field] for field in booking_fields} | {"services": []}
            bookings[row["booking_id"]] = booking
        if row["service_id"] is not None:
            booking["services"].append({field: row[field] for field in service_fields})
    for booking in bookings.values():
        booking["services"], amounts = booked_prices(booking["services"], booking)
        booking.update(quote_amounts(amounts))
    return {"customer_id": user["user_id"], "bookings": list(bookings.values())}


def editing_fields(request):
    address = request.service_address
    if address is not None:
        address = address.strip()
        if not address:
            raise HTTPException(422, "Service address cannot be empty")
    descriptions = {}
    for item in request.problem_descriptions:
        description = item.problem_description.strip()
        if not description:
            raise HTTPException(422, "Problem description cannot be empty")
        if item.service_id in descriptions:
            raise HTTPException(400, "Duplicate service IDs")
        descriptions[item.service_id] = description
    return address, descriptions


async def update_descriptions(db, booking_id, descriptions):
    if not descriptions:
        return
    result = await db.execute(text("""
        SELECT service_id FROM booking_items WHERE booking_id = :id AND service_id = ANY(:services)
    """), {"id": booking_id, "services": list(descriptions)})
    if set(result.scalars()) != set(descriptions):
        raise HTTPException(400, "Some services do not belong to this booking")
    for service_id, description in descriptions.items():
        await db.execute(text("""
            UPDATE booking_items SET problem_description = :description
            WHERE booking_id = :id AND service_id = :service
        """), {"id": booking_id, "service": service_id, "description": description})


async def _save_reschedule(db, booking, account, day, slots, instant):
    """Write schedule history and any return to pending under the caller's booking lock."""
    booking_id = booking["booking_id"]
    # A move with the same number of slots preserves the original tax and fee.
    tax = booking["tax_amount"]
    if len(slots) != booking["slot_count"]:
        base_price = await db.scalar(text("""
            SELECT COALESCE(sum(agreed_price), 0) FROM booking_items WHERE booking_id = :id
        """), {"id": booking_id})
        tax = pricing(base_price, len(slots), platform_fee=booking["platform_fee"])["tax_amount"]
    history = {
        "previous_appointment_date": booking["appointment_date"], "previous_slot_numbers": booking["slot_numbers"],
        "new_appointment_date": day, "new_slot_numbers": slots, "changed_by": account.account_type,
        "changed_at": instant,
    }
    await db.execute(text("""
        UPDATE bookings SET appointment_date = :day, slot_numbers = CAST(:slots AS smallint[]),
             tax_amount = :tax, status = 'pending',
             schedule_history = schedule_history || CAST(:history AS jsonb)
        WHERE booking_id = :id
    """), {"id": booking_id, "day": day, "slots": slots, "tax": tax,
           "history": json.dumps(jsonable_encoder([history]))})
    if booking["status"] == "accepted":
        await record_status(db, booking_id, "pending", account.account_type,
                            reason="Booking rescheduled for provider approval.", changed_at=instant,
                            previous_status=booking["status"], actor_id=account.account_id)


async def update_booking(booking_id, request, db, user):
    require_customer(user, "edit bookings")
    address, descriptions = editing_fields(request)
    has_schedule_input = request.appointment_date is not None or request.slot_numbers is not None
    ordinary_edit = address is not None or bool(descriptions)
    if not has_schedule_input and not ordinary_edit:
        raise HTTPException(400, "No changes provided")

    account = BookingAccount(account_type="customer", account_id=user["user_id"])
    async with write_transaction(db):
        booking = await lock_booking(db, booking_id, account, hide_ownership=True)
        instant, local_now = await clock(db)
        day = request.appointment_date or booking["appointment_date"]
        slots = request.slot_numbers or sorted(booking["slot_numbers"])
        changed = day != booking["appointment_date"] or slots != sorted(booking["slot_numbers"])
        if has_schedule_input:
            require_reschedulable(booking, instant)
        if ordinary_edit and booking["status"] != "pending":
            raise HTTPException(400, "Only pending bookings can be edited")
        if changed:
            validate_schedule(day, slots, local_now)
            await require_free_slots(db, booking["provider_id"], day, slots, exclude_booking_id=booking_id)
        await update_descriptions(db, booking_id, descriptions)
        if address is not None:
            await db.execute(text("UPDATE bookings SET service_address = :address WHERE booking_id = :id"),
                             {"id": booking_id, "address": address})
        if changed:
            await _save_reschedule(db, booking, account, day, slots, instant)
        result = await db.execute(text(f"""
            SELECT b.booking_id, {appointment_start_sql("b")} AS appointment_at, b.appointment_date,
                   b.slot_numbers, cardinality(b.slot_numbers) AS slot_count, b.service_address, b.status,
                   b.schedule_history, b.platform_fee, b.tax_amount,
                   COALESCE((SELECT sum(agreed_price) FROM booking_items WHERE booking_id = b.booking_id), 0)
                       AS base_subtotal
            FROM bookings AS b WHERE b.booking_id = :id
        """), {"id": booking_id})
        updated = dict(result.mappings().one())
        amounts = pricing(updated.pop("base_subtotal"), updated["slot_count"], platform_fee=updated["platform_fee"],
                          tax_amount=updated["tax_amount"])
        response_data = {"message": "Booking updated successfully", **updated, **quote_amounts(amounts)}
    if changed:
        await sync_booking_rescheduled(booking_id)
    return response_data
