import hmac
import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from html import escape
from math import ceil
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import settings
from app.schemas.booking_request_schema import BookingAccount
from app.services.booking_request_service import (
    booking_transaction, completion_dispute_error, completion_dispute_state, require_provider,
)
from app.services.email_service import email_is_configured, send_email
from app.services.scheduling_service import clock, lock_booking


OTP_LENGTH = 6
OTP_EXPIRY_SECONDS = 180
OTP_RESEND_COOLDOWN_SECONDS = 30
OTP_MAX_RESENDS = 5
OTP_MAX_WRONG_ATTEMPTS = 5
OTP_BLOCK_DURATION_SECONDS = 300
OTP_COUNT_WINDOW_SECONDS = 300
VERIFIABLE_DELIVERY_STATUSES = ("sent", "unknown")


@dataclass(frozen=True)
class OtpResult:
    outcome: Literal["issued", "cooldown", "blocked", "incorrect"]
    otp_id: UUID | None = None
    expires_at: datetime | None = None
    retry_after_seconds: int | None = None
    delivery_status: Literal["pending", "sent", "failed", "unknown"] | None = None
    resend_available_at: datetime | None = None
    remaining_attempts: int | None = None


@dataclass(frozen=True)
class PendingBookingOtp:
    otp_id: UUID
    booking_id: UUID
    created_at: datetime
    expires_at: datetime
    recipient_email: str = field(repr=False)
    code: str = field(repr=False)


def generate_otp() -> str:
    return f"{secrets.randbelow(10 ** OTP_LENGTH):0{OTP_LENGTH}d}"


def _hash_secret() -> bytes:
    secret = settings.otp_hash_secret.get_secret_value()
    if not secret.strip():
        raise HTTPException(503, "OTP service is currently unavailable.")
    return secret.encode("utf-8")


def require_otp_delivery_configuration() -> None:
    _hash_secret()
    if not email_is_configured():
        raise HTTPException(503, "Completion email delivery is currently unavailable.")


def otp_hash_is_configured() -> bool:
    return bool(settings.otp_hash_secret.get_secret_value().strip())


def hash_otp(code: str, *, otp_id: UUID, booking_id: UUID, purpose: str) -> str:
    message = f"{purpose}:{booking_id}:{otp_id}:{code}".encode("utf-8")
    return hmac.digest(_hash_secret(), message, "sha256").hex()


async def get_current_otp(connection: AsyncConnection, booking_id: UUID) -> RowMapping | None:
    """Read and lock the current OTP after the caller has locked the booking."""
    result = await connection.execute(text("""
        SELECT otp_id, otp_hash, hash_key_version, status, created_at, expires_at, blocked_until,
               otp_count, resend_count, wrong_attempt_count, delivery_status, requested_by_provider_id
        FROM public.otps
        WHERE booking_id = :booking_id AND type = 'booking_completion'
          AND deleted_at IS NULL AND status IN ('active', 'blocked')
        FOR UPDATE
    """), {"booking_id": booking_id})
    return result.mappings().one_or_none()


async def get_invalidated_predecessor(connection: AsyncConnection, booking_id: UUID) -> RowMapping | None:
    """Read the invalidated OTP that still has no replacement."""
    result = await connection.execute(text("""
        SELECT previous.otp_id, previous.status, previous.created_at, previous.expires_at,
               previous.blocked_until, previous.otp_count, previous.resend_count,
               previous.wrong_attempt_count, previous.delivery_status
        FROM public.otps AS previous
        WHERE previous.booking_id = :booking_id AND previous.type = 'booking_completion'
          AND previous.status = 'invalidated'
          AND NOT EXISTS (SELECT 1 FROM public.otps AS successor WHERE successor.previous_otp_id = previous.otp_id)
        ORDER BY previous.created_at DESC, previous.otp_id DESC
        LIMIT 1 FOR UPDATE OF previous
    """), {"booking_id": booking_id})
    return result.mappings().one_or_none()


async def invalidate_booking_otp(connection: AsyncConnection, booking_id: UUID, account: BookingAccount, now: datetime, *, reason="dispute_opened"):
    """Retire a booking's current code in the caller's locked transaction."""
    await connection.execute(text("""
        UPDATE public.otps
        SET status = 'invalidated', deleted_at = :now,
            attempt_history = attempt_history || CAST(:history AS jsonb)
        WHERE booking_id = :booking_id AND type = 'booking_completion'
          AND deleted_at IS NULL AND status IN ('active', 'blocked')
    """), {"booking_id": booking_id, "now": now, "history": _attempt_event("invalidated", reason, now, account)})


def otp_state(otp: RowMapping, now: datetime) -> Literal["active", "expired", "blocked"]:
    if otp["status"] == "blocked":
        return "blocked" if now < otp["blocked_until"] else "expired"
    return "active" if now < otp["expires_at"] else "expired"


async def lock_eligible_booking(
    connection: AsyncConnection,
    booking_id: UUID,
    account: BookingAccount,
    *,
    expected_status: Literal["in_progress", "awaiting_otp"] = "awaiting_otp",
) -> RowMapping:
    booking = await lock_booking(connection, booking_id, account)
    if expected_status == "in_progress" and booking["status"] != expected_status:
        raise HTTPException(409, "Completion can only be requested for a service in progress.")
    if booking["status"] != expected_status:
        raise HTTPException(409, "This booking is not awaiting OTP verification.")
    restriction = completion_dispute_error(await completion_dispute_state(connection, booking_id))
    if restriction is not None:
        raise HTTPException(409, restriction)
    return booking


def _attempt_event(event: str, outcome: str, instant: datetime, account: BookingAccount) -> str:
    return json.dumps([{
        "event": event,
        "outcome": outcome,
        "at": instant.isoformat(),
        "actor_role": account.account_type,
        "actor_id": str(account.account_id),
    }])


def blocked_result(otp: RowMapping, blocked_until: datetime, now: datetime) -> OtpResult:
    return OtpResult(
        "blocked", otp_id=otp["otp_id"], expires_at=otp["expires_at"],
        delivery_status=otp["delivery_status"],
        retry_after_seconds=ceil((blocked_until - now).total_seconds()), remaining_attempts=0,
    )


def otp_resend_wait(otp: RowMapping, now: datetime) -> OtpResult | None:
    if otp["blocked_until"] is not None and now < otp["blocked_until"]:
        return blocked_result(otp, otp["blocked_until"], now)
    resend_at = otp["created_at"] + timedelta(seconds=OTP_RESEND_COOLDOWN_SECONDS)
    if now < resend_at:
        return OtpResult(
            "cooldown", otp_id=otp["otp_id"], expires_at=otp["expires_at"],
            delivery_status=otp["delivery_status"], resend_available_at=resend_at,
            retry_after_seconds=ceil((resend_at - now).total_seconds()),
        )
    return None


def _next_otp_counts(otp: RowMapping, now: datetime) -> tuple[int, int, int]:
    """An expired block clears all counters. A new resend window preserves wrong attempts."""
    if otp["blocked_until"] is not None and now >= otp["blocked_until"]:
        return 1, 0, 0
    if now - otp["created_at"] >= timedelta(seconds=OTP_COUNT_WINDOW_SECONDS):
        return 1, 0, otp["wrong_attempt_count"]
    return otp["otp_count"] + 1, otp["resend_count"] + 1, otp["wrong_attempt_count"]


def _attempt_limit_reached(resend_count: int, wrong_attempt_count: int) -> bool:
    return resend_count >= OTP_MAX_RESENDS or wrong_attempt_count >= OTP_MAX_WRONG_ATTEMPTS


async def _record_attempt(
    connection: AsyncConnection,
    otp: RowMapping,
    account: BookingAccount,
    now: datetime,
    *,
    event: Literal["resend_requested", "incorrect_attempt"],
    resend_count: int,
    wrong_attempt_count: int,
) -> OtpResult:
    should_block = _attempt_limit_reached(resend_count, wrong_attempt_count)
    blocked_until = now + timedelta(seconds=OTP_BLOCK_DURATION_SECONDS) if should_block else None
    otp_id = otp["otp_id"]
    outcome = "blocked" if should_block else "incorrect"
    # A new resend block on an invalidated predecessor keeps it retired. Its
    # original invalidation time stays in history when deleted_at advances to satisfy the timestamp constraints.
    status = "invalidated" if otp["status"] == "invalidated" else ("blocked" if should_block else "active")
    await connection.execute(text("""
        UPDATE public.otps
        SET resend_count = :resend_count, wrong_attempt_count = :wrong_attempt_count,
            last_attempted_at = :now, status = CAST(:status AS public.otp_status),
            blocked_at = :blocked_at, blocked_until = :blocked_until,
            deleted_at = CASE WHEN deleted_at IS NOT NULL THEN :now ELSE deleted_at END,
            attempt_history = attempt_history || CAST(:history AS jsonb)
        WHERE otp_id = :otp_id
    """), {
        "otp_id": otp_id,
        "resend_count": resend_count,
        "wrong_attempt_count": wrong_attempt_count,
        "now": now,
        "status": status,
        "blocked_at": now if should_block else None,
        "blocked_until": blocked_until,
        "history": _attempt_event(event, outcome, now, account),
    })
    if blocked_until is not None:
        return blocked_result(otp, blocked_until, now)
    return OtpResult(
        "incorrect", otp_id=otp_id, expires_at=otp["expires_at"], delivery_status=otp["delivery_status"],
        remaining_attempts=OTP_MAX_WRONG_ATTEMPTS - wrong_attempt_count,
    )


async def record_locked_incorrect_attempt(
    connection: AsyncConnection, otp: RowMapping, account: BookingAccount, now: datetime,
) -> OtpResult:
    """Update the active OTP already locked and compared by the caller."""
    return await _record_attempt(
        connection, otp, account, now, event="incorrect_attempt",
        resend_count=otp["resend_count"], wrong_attempt_count=otp["wrong_attempt_count"] + 1,
    )


async def prepare_booking_otp(
    connection: AsyncConnection,
    booking_id: UUID,
    booking: RowMapping,
    account: BookingAccount,
    *,
    initial: bool = False,
) -> PendingBookingOtp | OtpResult:
    """Store the OTP in the caller's locked booking transaction."""
    current = await get_current_otp(connection, booking_id)
    if initial and current is not None:
        raise HTTPException(409, "A completion OTP already exists for this booking.")

    previous = current if current is not None else await get_invalidated_predecessor(connection, booking_id)
    now, _ = await clock(connection)
    previous_id = None
    otp_count, resend_count, wrong_attempt_count = 1, 0, 0
    if previous is not None:
        wait = otp_resend_wait(previous, now)
        if wait is not None:
            return wait
        otp_count, resend_count, wrong_attempt_count = _next_otp_counts(previous, now)
        if _attempt_limit_reached(resend_count, wrong_attempt_count):
            return await _record_attempt(
                connection, previous, account, now, event="resend_requested",
                resend_count=resend_count, wrong_attempt_count=wrong_attempt_count,
            )
        previous_id = previous["otp_id"]
    if current is not None:
        retired_status = "expired" if otp_state(current, now) == "expired" else "replaced"
        await connection.execute(text("""
            UPDATE public.otps
            SET status = CAST(:status AS public.otp_status), deleted_at = :now,
                attempt_history = attempt_history || CAST(:history AS jsonb)
            WHERE otp_id = :otp_id
        """), {
            "otp_id": previous_id, "status": retired_status, "now": now,
            "history": _attempt_event("retired", retired_status, now, account),
        })

    recipient_email = await connection.scalar(
        text("SELECT email FROM customers WHERE id = :customer_id"),
        {"customer_id": booking["customer_id"]},
    )
    if not recipient_email or not recipient_email.strip():
        raise HTTPException(409, "The booking customer has no registered email address.")

    otp_id = uuid4()
    code = await _unused_booking_otp(connection, booking_id) if previous_id is not None else generate_otp()
    expires_at = now + timedelta(seconds=OTP_EXPIRY_SECONDS)
    await connection.execute(text("""
        INSERT INTO public.otps (
            otp_id, type, booking_id, user_id, user_role, recipient_email, otp_hash,
            status, otp_count, resend_count, wrong_attempt_count, previous_otp_id,
            requested_by_provider_id, created_at, expires_at, delivery_status, attempt_history
        ) VALUES (
            :otp_id, 'booking_completion', :booking_id, :customer_id, 'customer', :recipient_email, :otp_hash,
            'active', :otp_count, :resend_count, :wrong_attempt_count, :previous_otp_id,
            :provider_id, :now, :expires_at, 'pending', CAST(:history AS jsonb)
        )
    """), {
        "otp_id": otp_id, "booking_id": booking_id, "customer_id": booking["customer_id"],
        "provider_id": booking["provider_id"], "recipient_email": recipient_email,
        "otp_hash": hash_otp(code, otp_id=otp_id, booking_id=booking_id, purpose="booking_completion"),
        "otp_count": otp_count, "resend_count": resend_count, "wrong_attempt_count": wrong_attempt_count,
        "previous_otp_id": previous_id, "now": now, "expires_at": expires_at,
        "history": _attempt_event("issued" if previous_id is None else "resent", "pending", now, account),
    })
    return PendingBookingOtp(otp_id, booking_id, now, expires_at, recipient_email, code)


async def _unused_booking_otp(connection: AsyncConnection, booking_id: UUID) -> str:
    """Keep a previously emailed code from matching a replacement by chance."""
    result = await connection.execute(text("""
        SELECT otp_id, otp_hash FROM public.otps
        WHERE booking_id = :booking_id AND type = 'booking_completion' AND hash_key_version = 1
    """), {"booking_id": booking_id})
    issued = result.mappings().all()
    for _ in range(10):
        code = generate_otp()
        if not any(hmac.compare_digest(
            hash_otp(code, otp_id=row["otp_id"], booking_id=booking_id, purpose="booking_completion"), row["otp_hash"],
        ) for row in issued):
            return code
    raise HTTPException(503, "Could not generate a fresh completion code. Please try again.")


def _completion_email(pending: PendingBookingOtp) -> tuple[str, str]:
    validity = f"This code expires in {OTP_EXPIRY_SECONDS // 60} minutes."
    confirm = "If the work is complete and you’re satisfied, share this code only with your assigned provider. Once they verify it, you can pay for the service."
    dispute = "If something is wrong, keep the code private. Open your booking and select “Report a problem” before verification. Save your complaint and complete payment to submit the dispute."
    footer = "KaajShongi sent this automated email. Please do not reply."
    plain = (
        f"KaajShongi\n\nYour service completion code is {pending.code}. {validity}\n\n"
        f"{confirm}\n\n{dispute}\n\nBooking reference: {pending.booking_id}\n\n{footer}"
    )
    html = f"""<!doctype html>
<html lang="en"><body style="margin:0;background:#FFFFFF;color:#203D35;font:16px/1.5 Arial,sans-serif">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#FFFFFF">
  <tr><td align="center" style="padding:24px 12px">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
           style="max-width:540px;border:1px solid #DCE5E0;border-radius:12px">
      <tr><td align="center" bgcolor="#203D35" style="padding:18px;color:#FFFFFF;font-size:24px;font-weight:bold;border-radius:11px 11px 0 0">
        KaajShongi
      </td></tr>
      <tr><td align="center" style="padding:24px 16px 0">
        <h1 style="margin:0;font-size:21px">Confirm service completion</h1>
        <div dir="ltr" style="margin:16px 0;font:bold 38px monospace;letter-spacing:5px;user-select:all">{escape(pending.code)}</div>
        <strong style="color:#3E6A59">{validity}</strong>
      </td></tr>
      <tr><td style="padding:8px 24px 20px">
        <p>{confirm}</p>
        <p>{dispute}</p>
        <div style="font-size:13px;color:#3E6A59">Booking reference<br>
          <span style="word-break:break-all">{escape(str(pending.booking_id))}</span>
        </div>
      </td></tr>
    </table>
    <p style="font-size:12px;color:#3E6A59">{footer}</p>
  </td></tr>
</table></body></html>"""
    return plain, html


async def deliver_booking_otp(pending: PendingBookingOtp) -> OtpResult:
    """Send once after the issuance transaction has committed."""
    plain, html = _completion_email(pending)
    delivery = await send_email(
        recipient_email=pending.recipient_email,
        subject="KaajShongi service completion code",
        text_content=plain,
        html_content=html,
    )
    delivery_status = {"accepted": "sent", "failed": "failed", "uncertain": "unknown"}[delivery.outcome]
    async with booking_transaction(write=True) as connection:
        # Record the outcome on the original row even if it was replaced during delivery.
        await connection.execute(text("""
            UPDATE public.otps
            SET delivery_status = CAST(:delivery_status AS public.otp_delivery_status),
                delivery_message_id = :message_id,
                sent_at = CASE WHEN :delivery_status = 'sent' THEN GREATEST(clock_timestamp(), created_at) END
            WHERE otp_id = :otp_id AND delivery_status = 'pending'
        """), {"otp_id": pending.otp_id, "delivery_status": delivery_status, "message_id": delivery.message_id})
    return OtpResult(
        "issued", otp_id=pending.otp_id, expires_at=pending.expires_at, delivery_status=delivery_status,
        resend_available_at=pending.created_at + timedelta(seconds=OTP_RESEND_COOLDOWN_SECONDS),
    )


async def request_booking_otp(booking_id: UUID, account: BookingAccount) -> OtpResult:
    """Issue or resend for the assigned provider and submit after the OTP commits."""
    require_provider(account)
    async with booking_transaction(write=True) as connection:
        booking = await lock_eligible_booking(connection, booking_id, account)
        require_otp_delivery_configuration()
        pending = await prepare_booking_otp(connection, booking_id, booking, account)
    if isinstance(pending, OtpResult):
        return pending
    return await deliver_booking_otp(pending)


async def consume_booking_otp(
    connection: AsyncConnection, booking_id: UUID, otp_id: UUID, account: BookingAccount, now: datetime,
) -> None:
    consumed = await connection.scalar(text("""
        UPDATE public.otps
        SET status = 'verified', verified_at = :now, verified_by_provider_id = :provider_id,
            deleted_at = :now, last_attempted_at = :now, attempt_history = attempt_history || CAST(:history AS jsonb)
        WHERE otp_id = :otp_id AND booking_id = :booking_id AND type = 'booking_completion'
          AND requested_by_provider_id = :provider_id AND status = 'active' AND deleted_at IS NULL
          AND expires_at > :now AND delivery_status IN ('sent', 'unknown')
        RETURNING otp_id
    """), {
        "otp_id": otp_id, "booking_id": booking_id, "provider_id": account.account_id, "now": now,
        "history": _attempt_event("verified", "completed", now, account),
    })
    if consumed is None:
        raise HTTPException(409, "This completion code is no longer available.")
