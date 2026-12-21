from fastapi import HTTPException

from app.schemas.booking_request_schema import CompletionOtpAction
from app.services import booking_completion_service as completion
from app.services import booking_dispute_service as disputes
from app.services import booking_request_service as service
from app.services import otp_service
from app.services.booking_progress_stream import stream_booking_progress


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


async def update_booking_progress(booking_id, account, status):
    if status == "awaiting_otp":
        updated = await completion.request_completion(booking_id, account)
        return {**updated, "otp": _otp_response(updated["otp"])}
    return await service.update_service_progress(booking_id, account, status)


async def get_completion_status(booking_id, account):
    return await completion.get_completion_status(booking_id, account)


async def save_statement(booking_id, account, body, files, supabase, dispute_id=None):
    return await disputes.save_statement(booking_id, account, body, files or [], supabase, dispute_id=dispute_id)


async def current_draft(booking_id, account, discard=None):
    return await disputes.current_draft(booking_id, account, discard=discard)


async def dispute_checkout(db, booking_id, account, intent_id):
    from app.services.checkout_service import start_checkout

    disputes.require_customer(account)
    return await start_checkout(db, booking_id, account.account_id, intent_id=intent_id)


async def get_booking_disputes(booking_id, account, supabase):
    return await disputes.list_booking_disputes(booking_id, account, supabase)


async def add_dispute_images(booking_id, dispute_id, account, files, supabase):
    return await disputes.add_dispute_images(booking_id, dispute_id, account, files, supabase)


async def resend_completion_otp(booking_id, account):
    result = await otp_service.request_booking_otp(booking_id, account)
    return {"booking_id": booking_id, "status": "awaiting_otp", "otp": _otp_response(result)}


async def verify_completion_otp(booking_id, account, code):
    result = await completion.verify_completion(booking_id, account, code)
    if isinstance(result, otp_service.OtpResult):
        _otp_response(result)
    return result


def _otp_response(result):
    response = CompletionOtpAction.model_validate(result, from_attributes=True)
    if response.retry_after_seconds is not None:
        raise HTTPException(
            429, detail=response.model_dump(mode="json"),
            headers={"Retry-After": str(response.retry_after_seconds)},
        )
    if response.outcome == "incorrect":
        raise HTTPException(422, detail=response.model_dump(mode="json"))
    return response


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


async def booking_progress_stream(websocket, booking_id):
    await stream_booking_progress(websocket, booking_id)


async def get_active_provider_bookings(account, page, limit):
    return await service.get_active_provider_bookings(account, page, limit)
