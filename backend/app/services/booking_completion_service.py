from hmac import compare_digest
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text

from app.schemas.booking_request_schema import BookingAccount
from app.services import otp_service as otp
from app.services.booking_request_service import (
    booking_transaction,
    completion_dispute_error,
    completion_dispute_state,
    complete_service_execution,
    require_provider,
    save_status,
)
from app.services.email_service import email_is_configured
from app.services.scheduling_service import clock, lock_booking


async def request_completion(booking_id: UUID, account: BookingAccount):
    require_provider(account)
    async with booking_transaction(write=True) as connection:
        booking = await otp.lock_eligible_booking(connection, booking_id, account, expected_status="in_progress")
        otp.require_otp_delivery_configuration()
        pending = await otp.prepare_booking_otp(connection, booking_id, booking, account, initial=True)
        if isinstance(pending, otp.OtpResult):
            return {"booking_id": booking_id, "status": booking["status"], "otp": pending}
        updated = await save_status(
            connection, booking_id, "awaiting_otp", account, pending.created_at, previous_status=booking["status"],
        )
    return {**updated, "otp": await otp.deliver_booking_otp(pending)}


async def get_completion_status(booking_id: UUID, account: BookingAccount):
    async with booking_transaction(write=True) as connection:
        booking = await lock_booking(connection, booking_id, account)
        dispute = await completion_dispute_state(connection, booking_id)
        dispute_restricted = completion_dispute_error(dispute) is not None
        status = booking["status"]
        result = {
            "booking_id": booking_id,
            "status": status,
            "otp_status": "none",
            "delivery_status": None,
            "expires_at": None,
            "resend_allowed": False,
            "resend_cooldown_seconds": 0,
            "resend_limit_reached": False,
            "block_remaining_seconds": 0,
            "verification_allowed": False,
            "dispute_restricted": dispute_restricted,
            **dispute,
            "fresh_otp_allowed": False,
        }
        if status == "completed":
            verified = (await connection.execute(text("""
                SELECT delivery_status, expires_at FROM public.otps
                WHERE booking_id = :id AND type = 'booking_completion' AND status = 'verified'
            """), {"id": booking_id})).mappings().one_or_none()
            if verified is not None:
                result.update(otp_status="verified", completion_method="otp", **verified)
            else:
                settled = await connection.scalar(text("""
                    SELECT settlement_dispute_id FROM booking_status_history
                    WHERE booking_id=:id AND status='completed' AND admin_id IS NOT NULL
                """), {"id": booking_id})
                result["completion_method"] = "admin_settlement" if settled else "legacy"
            return result
        if status != "awaiting_otp":
            return result

        current = await otp.get_current_otp(connection, booking_id)
        previous = current if current is not None else await otp.get_invalidated_predecessor(connection, booking_id)
        can_act = (
            account.account_type == "provider"
            and not dispute_restricted
            and otp.otp_hash_is_configured()
        )
        can_send = can_act and email_is_configured()
        if previous is None:
            result.update(resend_allowed=can_send, fresh_otp_allowed=can_send)
            return result
        now, _ = await clock(connection)
        state = otp.otp_state(current, now) if current is not None else "invalidated"
        wait = otp.otp_resend_wait(previous, now)
        # The fifth eligible request records the block. Expose it until the block exists.
        limit_reached = wait is not None and wait.outcome == "blocked" and previous["resend_count"] >= otp.OTP_MAX_RESENDS
        can_resend = can_send and wait is None
        result.update(
            otp_status=state, delivery_status=previous["delivery_status"], expires_at=previous["expires_at"],
            resend_allowed=can_resend, fresh_otp_allowed=current is None and can_resend,
            resend_cooldown_seconds=wait.retry_after_seconds if wait and wait.outcome == "cooldown" else 0,
            resend_limit_reached=limit_reached,
            block_remaining_seconds=wait.retry_after_seconds if wait and wait.outcome == "blocked" else 0,
            verification_allowed=(
                can_act and state == "active" and current["hash_key_version"] == 1
                and current["requested_by_provider_id"] == account.account_id
                and current["delivery_status"] in otp.VERIFIABLE_DELIVERY_STATUSES
            ),
        )
        return result


async def verify_completion(booking_id: UUID, account: BookingAccount, code: str):
    require_provider(account)
    async with booking_transaction(write=True) as connection:
        booking = await otp.lock_eligible_booking(connection, booking_id, account)
        current = await otp.get_current_otp(connection, booking_id)
        now, _ = await clock(connection)
        if current is None or current["requested_by_provider_id"] != account.account_id:
            raise HTTPException(409, "There is no current completion code for this booking.")
        state = otp.otp_state(current, now)
        if state == "blocked":
            return otp.blocked_result(current, current["blocked_until"], now)
        if state == "expired":
            raise HTTPException(409, "The completion code has expired.")
        if current["delivery_status"] not in otp.VERIFIABLE_DELIVERY_STATUSES:
            raise HTTPException(409, "The completion code is not available for verification.")
        if current["hash_key_version"] != 1:
            raise HTTPException(409, "Request a new completion code.")

        otp_id = current["otp_id"]
        candidate = otp.hash_otp(code, otp_id=otp_id, booking_id=booking_id, purpose="booking_completion")
        if not compare_digest(candidate, current["otp_hash"]):
            # Returning the failure lets the attempt commit before the API sends an error.
            return await otp.record_locked_incorrect_attempt(connection, current, account, now)

        await otp.consume_booking_otp(connection, booking_id, otp_id, account, now)
        await connection.execute(text("""
            UPDATE booking_dispute_intents SET status='expired',closed_at=:now,updated_at=:now
            WHERE booking_id=:id AND status='draft'
        """), {"id": booking_id, "now": now})
        await complete_service_execution(connection, booking_id, now)
        return await save_status(connection, booking_id, "completed", account, now, previous_status=booking["status"])
