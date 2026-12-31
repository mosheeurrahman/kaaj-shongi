from fastapi import HTTPException

from app.schemas.booking_request_schema import BookingAccount
from app.services import scheduling_service


async def customer_availability(db, user, provider_id, day, exclude_booking_id):
    if user["role"] != "customer":
        raise HTTPException(403, "Only customers can check booking availability.")
    account = BookingAccount(account_type="customer", account_id=user["user_id"])
    return await scheduling_service.provider_availability(db, provider_id, day, account, exclude_booking_id)


async def provider_schedule(db, account, day):
    if account.account_type != "provider":
        raise HTTPException(403, "Only providers can view their daily schedule.")
    return await scheduling_service.provider_schedule(db, account.account_id, day)


async def update_schedule_slot(db, account, change):
    if account.account_type != "provider":
        raise HTTPException(403, "Only providers can change their availability.")
    await scheduling_service.update_schedule_slot(db, account.account_id, change)
