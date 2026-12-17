from fastapi import HTTPException

from app.services import booking_request_service as service


async def get_booking_requests(account, status, page, limit):
    service.require_provider(account)
    return await service.booking_page(account, status, page, limit)


async def get_my_bookings(account, status, page, limit):
    if account.account_type != "customer":
        raise HTTPException(403, "Only customers can perform this booking operation.")
    return await service.booking_page(account, status, page, limit)


async def get_booking_summary(account):
    return await service.get_booking_summary(account)


async def get_booking_details(booking_id, account):
    return await service.get_booking_details(booking_id, account)


async def get_booking_history(booking_id, account):
    return await service.get_booking_history(booking_id, account)


async def get_booking_progress(booking_id, account):
    return await service.get_booking_progress(booking_id, account)


async def get_customer_booking_notifications(account, limit):
    if account.account_type != "customer":
        raise HTTPException(403, "Only customers can view booking notifications.")
    return await service.get_customer_booking_notifications(account, limit)


async def accept_booking(booking_id, account):
    return await service.accept_booking(booking_id, account)


async def decline_booking(booking_id, account, reason):
    return await service.decline_booking(booking_id, account, reason)


async def cancel_booking(booking_id, account, reason):
    return await service.cancel_booking(booking_id, account, reason)


async def get_cancellation_eligibility(booking_id, account):
    return await service.get_cancellation_eligibility(booking_id, account)
