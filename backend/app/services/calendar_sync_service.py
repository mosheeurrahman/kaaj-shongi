# Feature 2.1: Calendar Synchronization — Member 4 (Fuad)

import logging
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode
from uuid import UUID

import httpx
import jwt
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.booking_schedule import APPOINTMENT_TIMEZONE, SLOTS, appointment_start_sql
from app.database import AsyncSessionLocal

logger = logging.getLogger(__name__)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
GOOGLE_CALENDAR_API = "https://www.googleapis.com/calendar/v3"
GOOGLE_SCOPES = "https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/userinfo.email"
DHAKA_TZ = timezone(timedelta(hours=6))


def is_google_configured() -> bool:
    """Return True when Google OAuth client credentials are configured."""
    return bool(settings.google_client_id.strip() and settings.google_client_secret.strip())


def _slot_window_strings(slot_numbers: list[int]) -> tuple[str, str]:
    ordered = sorted(slot_numbers) if slot_numbers else [1]
    start_t = SLOTS[ordered[0]][0]
    end_t = SLOTS[ordered[-1]][1]
    return start_t.strftime("%H:%M"), end_t.strftime("%H:%M")


def _slot_datetimes_iso(appointment_date: date, slot_numbers: list[int]) -> tuple[str, str]:
    ordered = sorted(slot_numbers) if slot_numbers else [1]
    start_t = SLOTS[ordered[0]][0]
    end_t = SLOTS[ordered[-1]][1]
    start_dt = datetime.combine(appointment_date, start_t, tzinfo=DHAKA_TZ)
    end_dt = datetime.combine(appointment_date, end_t, tzinfo=DHAKA_TZ)
    return start_dt.isoformat(), end_dt.isoformat()


def _slot_labels(slot_numbers: list[int]) -> str:
    parts = []
    for slot in sorted(slot_numbers or []):
        if slot in SLOTS:
            s_t, e_t = SLOTS[slot]
            parts.append(f"Slot {slot} ({s_t.strftime('%I:%M %p')} - {e_t.strftime('%I:%M %p')})")
    return ", ".join(parts) if parts else "Scheduled Slot"


def build_google_connect_url(account_type: str, account_id: str) -> str:
    """Generate a Google OAuth 2.0 consent URL with a signed state token."""
    if not is_google_configured():
        raise HTTPException(
            status_code=503,
            detail="Google Calendar API credentials (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET) are not configured yet.",
        )

    now = datetime.now(timezone.utc)
    state_token = jwt.encode(
        {
            "account_type": account_type,
            "account_id": str(account_id),
            "purpose": "google_calendar_oauth",
            "iat": now,
            "exp": now + timedelta(minutes=10),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )

    params = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": settings.google_redirect_uri,
            "response_type": "code",
            "scope": GOOGLE_SCOPES,
            "access_type": "offline",
            "prompt": "consent",
            "state": state_token,
        }
    )
    return f"{GOOGLE_AUTH_URL}?{params}"


async def handle_google_callback(code: str | None, state: str | None, error: str | None, db: AsyncSession) -> str:
    """Exchange OAuth authorization code for tokens, save connection, and return frontend redirect URL."""
    frontend_base = settings.frontend_urls[0] if settings.frontend_urls else "http://localhost:5173"

    if error:
        return f"{frontend_base}/calendar?google=denied"
    if not code or not state:
        return f"{frontend_base}/calendar?google=error"
    if not is_google_configured():
        return f"{frontend_base}/calendar?google=unconfigured"

    try:
        payload = jwt.decode(state, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.InvalidTokenError:
        return f"{frontend_base}/calendar?google=invalid_state"

    if payload.get("purpose") != "google_calendar_oauth":
        return f"{frontend_base}/calendar?google=invalid_state"

    account_type = payload.get("account_type")
    account_id = payload.get("account_id")
    if account_type not in ("customer", "provider") or not account_id:
        return f"{frontend_base}/calendar?google=invalid_state"

    async with httpx.AsyncClient(timeout=20.0) as client:
        token_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": settings.google_redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if token_resp.status_code != 200:
            logger.warning("Google OAuth token exchange failed: %s", token_resp.text)
            return f"{frontend_base}/calendar?google=token_error"

        token_data = token_resp.json()
        access_token = token_data.get("access_token")
        refresh_token = token_data.get("refresh_token")
        expires_in = int(token_data.get("expires_in", 3600))
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)

        user_resp = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        google_email = "Connected Google Account"
        if user_resp.status_code == 200:
            google_email = user_resp.json().get("email") or google_email

    await db.execute(
        text("""
            INSERT INTO calendar_connections (
                account_type, account_id, google_email, access_token, refresh_token, token_expires_at, updated_at
            )
            VALUES (
                :account_type, :account_id, :google_email, :access_token, :refresh_token, :token_expires_at, CURRENT_TIMESTAMP
            )
            ON CONFLICT (account_type, account_id) DO UPDATE SET
                google_email = EXCLUDED.google_email,
                access_token = EXCLUDED.access_token,
                refresh_token = COALESCE(EXCLUDED.refresh_token, calendar_connections.refresh_token),
                token_expires_at = EXCLUDED.token_expires_at,
                updated_at = CURRENT_TIMESTAMP
        """),
        {
            "account_type": account_type,
            "account_id": account_id,
            "google_email": google_email,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_expires_at": expires_at,
        },
    )
    await db.commit()
    return f"{frontend_base}/calendar?google=connected"


async def get_calendar_status(account_type: str, account_id: str, db: AsyncSession) -> dict:
    """Return Google Calendar connection status for the authenticated user."""
    result = await db.execute(
        text("""
            SELECT google_email, calendar_id, connected_at
            FROM calendar_connections
            WHERE account_type = :account_type AND account_id = :account_id
        """),
        {"account_type": account_type, "account_id": str(account_id)},
    )
    row = result.mappings().first()
    return {
        "google_configured": is_google_configured(),
        "connected": row is not None,
        "google_email": row["google_email"] if row else None,
        "calendar_id": row["calendar_id"] if row else None,
        "connected_at": row["connected_at"] if row else None,
    }


async def disconnect_google_calendar(account_type: str, account_id: str, db: AsyncSession) -> dict:
    """Disconnect Google Calendar for the authenticated user."""
    await db.execute(
        text("""
            DELETE FROM calendar_connections
            WHERE account_type = :account_type AND account_id = :account_id
        """),
        {"account_type": account_type, "account_id": str(account_id)},
    )
    await db.execute(
        text("""
            DELETE FROM calendar_events
            WHERE account_type = :account_type AND account_id = :account_id
        """),
        {"account_type": account_type, "account_id": str(account_id)},
    )
    await db.commit()
    return {"disconnected": True, "message": "Google Calendar disconnected."}


async def get_personal_appointments(
    account_type: str,
    account_id: str,
    db: AsyncSession,
    month: str | None = None,
    include_past: bool = False,
) -> dict:
    """List appointments for the user's personal application calendar."""
    role_filter = "b.customer_id = :account_id" if account_type == "customer" else "b.provider_id = :account_id"
    counterparty_role = "provider" if account_type == "customer" else "customer"
    counterparty_join = (
        "JOIN providers cp ON cp.id = b.provider_id"
        if account_type == "customer"
        else "JOIN customers cp ON cp.id = b.customer_id"
    )

    filters = [role_filter, "b.status IN ('pending', 'accepted')"]
    params: dict = {"account_id": str(account_id), "account_type": account_type}

    if not include_past:
        filters.append("b.appointment_date >= (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Dhaka')::date")

    if month:
        try:
            year_s, mon_s = month.split("-")
            month_start = date(int(year_s), int(mon_s), 1)
            next_month = (
                date(month_start.year + 1, 1, 1)
                if month_start.month == 12
                else date(month_start.year, month_start.month + 1, 1)
            )
            filters.append("b.appointment_date >= :m_start AND b.appointment_date < :m_end")
            params["m_start"] = month_start
            params["m_end"] = next_month
        except ValueError:
            raise HTTPException(status_code=400, detail="month must be in YYYY-MM format.")

    where_clause = " AND ".join(filters)
    result = await db.execute(
        text(f"""
            SELECT
                b.booking_id,
                b.status,
                b.appointment_date,
                b.slot_numbers,
                {appointment_start_sql("b")} AS appointment_at,
                b.service_address,
                b.platform_fee,
                b.tax_amount,
                cp.name AS counterparty_name,
                COALESCE(
                    ARRAY_AGG(s.service_name ORDER BY s.service_name) FILTER (WHERE s.service_name IS NOT NULL),
                    ARRAY[]::VARCHAR[]
                ) AS service_names,
                COALESCE(SUM(bi.agreed_price), 0) AS subtotal,
                ce.google_event_id,
                ce.sync_status
            FROM bookings b
            {counterparty_join}
            LEFT JOIN booking_items bi ON bi.booking_id = b.booking_id
            LEFT JOIN services s ON s.service_id = bi.service_id
            LEFT JOIN calendar_events ce
                ON ce.booking_id = b.booking_id
               AND ce.account_type = :account_type
               AND ce.account_id = :account_id
            WHERE {where_clause}
            GROUP BY
                b.booking_id, b.status, b.appointment_date, b.slot_numbers,
                b.service_address, b.platform_fee, b.tax_amount,
                cp.name, ce.google_event_id, ce.sync_status
            ORDER BY b.appointment_date ASC, b.slot_numbers ASC
        """),
        params,
    )

    appointments = []
    for row in result.mappings().all():
        start_str, end_str = _slot_window_strings(row["slot_numbers"])
        total_amount = float(row["subtotal"]) + float(row["platform_fee"]) + float(row["tax_amount"])
        appointments.append(
            {
                "booking_id": row["booking_id"],
                "status": row["status"],
                "appointment_date": row["appointment_date"],
                "slot_numbers": list(row["slot_numbers"]),
                "start_time": start_str,
                "end_time": end_str,
                "appointment_at": row["appointment_at"],
                "service_names": list(row["service_names"]),
                "service_address": row["service_address"],
                "counterparty_role": counterparty_role,
                "counterparty_name": row["counterparty_name"],
                "total_amount": round(total_amount, 2),
                "google_synced": bool(row["google_event_id"] and row["sync_status"] == "synced"),
                "google_event_id": row["google_event_id"],
            }
        )

    return {"count": len(appointments), "appointments": appointments}


async def _load_booking_event_details(booking_id: UUID, db: AsyncSession) -> dict | None:
    result = await db.execute(
        text("""
            SELECT
                b.booking_id,
                b.customer_id,
                b.provider_id,
                b.status,
                b.appointment_date,
                b.slot_numbers,
                b.service_address,
                b.platform_fee,
                b.tax_amount,
                c.name AS customer_name,
                p.name AS provider_name,
                COALESCE(
                    ARRAY_AGG(s.service_name ORDER BY s.service_name) FILTER (WHERE s.service_name IS NOT NULL),
                    ARRAY[]::VARCHAR[]
                ) AS service_names,
                COALESCE(SUM(bi.agreed_price), 0) AS subtotal
            FROM bookings b
            JOIN customers c ON c.id = b.customer_id
            JOIN providers p ON p.id = b.provider_id
            LEFT JOIN booking_items bi ON bi.booking_id = b.booking_id
            LEFT JOIN services s ON s.service_id = bi.service_id
            WHERE b.booking_id = :booking_id
            GROUP BY
                b.booking_id, b.customer_id, b.provider_id, b.status,
                b.appointment_date, b.slot_numbers, b.service_address,
                b.platform_fee, b.tax_amount, c.name, p.name
        """),
        {"booking_id": str(booking_id)},
    )
    row = result.mappings().first()
    return dict(row) if row else None


def _build_google_event_payload(booking: dict, viewer_role: str) -> dict:
    service_list = list(booking.get("service_names") or [])
    services_label = ", ".join(service_list) if service_list else "Service Appointment"
    start_iso, end_iso = _slot_datetimes_iso(booking["appointment_date"], booking["slot_numbers"])
    slots_label = _slot_labels(booking["slot_numbers"])
    total_amount = float(booking["subtotal"]) + float(booking["platform_fee"]) + float(booking["tax_amount"])

    counterparty_line = (
        f"Provider: {booking['provider_name']}"
        if viewer_role == "customer"
        else f"Customer: {booking['customer_name']}"
    )
    status_suffix = " (Pending Re-confirmation)" if booking["status"] == "pending" else ""

    return {
        "summary": f"KaajShongi: {services_label}{status_suffix}",
        "location": booking["service_address"],
        "description": (
            f"Booking Reference: {booking['booking_id']}\n"
            f"Status: {booking['status'].upper()}\n"
            f"Services: {services_label}\n"
            f"Appointment Slot(s): {slots_label}\n"
            f"{counterparty_line}\n"
            f"Service Address: {booking['service_address']}\n"
            f"Total Amount: ৳{total_amount:.2f}"
        ),
        "start": {"dateTime": start_iso, "timeZone": APPOINTMENT_TIMEZONE},
        "end": {"dateTime": end_iso, "timeZone": APPOINTMENT_TIMEZONE},
    }


async def _ensure_valid_access_token(conn_row: dict, db: AsyncSession, client: httpx.AsyncClient) -> str | None:
    access_token = conn_row["access_token"]
    expires_at = conn_row["token_expires_at"]
    refresh_token = conn_row["refresh_token"]

    if expires_at is not None and expires_at > datetime.now(timezone.utc) + timedelta(minutes=2):
        return access_token

    if not refresh_token or not is_google_configured():
        return access_token

    resp = await client.post(
        GOOGLE_TOKEN_URL,
        data={
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    if resp.status_code != 200:
        logger.warning("Failed to refresh Google Calendar access token: %s", resp.text)
        return None

    token_data = resp.json()
    new_token = token_data.get("access_token")
    new_expiry = datetime.now(timezone.utc) + timedelta(seconds=int(token_data.get("expires_in", 3600)))

    await db.execute(
        text("""
            UPDATE calendar_connections
            SET access_token = :access_token, token_expires_at = :expires_at, updated_at = CURRENT_TIMESTAMP
            WHERE id = :id
        """),
        {"access_token": new_token, "expires_at": new_expiry, "id": str(conn_row["id"])},
    )
    await db.commit()
    return new_token


async def _upsert_google_event_for_account(
    booking: dict,
    account_type: str,
    account_id: str,
    db: AsyncSession,
    client: httpx.AsyncClient,
) -> str | None:
    conn_res = await db.execute(
        text("""
            SELECT id, access_token, refresh_token, token_expires_at, calendar_id
            FROM calendar_connections
            WHERE account_type = :account_type AND account_id = :account_id
        """),
        {"account_type": account_type, "account_id": str(account_id)},
    )
    conn_row = conn_res.mappings().first()
    if conn_row is None:
        return None

    access_token = await _ensure_valid_access_token(dict(conn_row), db, client)
    if not access_token:
        return None

    existing_event_id = (
        await db.execute(
            text("""
                SELECT google_event_id FROM calendar_events
                WHERE booking_id = :booking_id AND account_type = :account_type AND account_id = :account_id
            """),
            {"booking_id": str(booking["booking_id"]), "account_type": account_type, "account_id": str(account_id)},
        )
    ).scalar_one_or_none()

    calendar_id = conn_row["calendar_id"] or "primary"
    payload = _build_google_event_payload(booking, account_type)
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

    if existing_event_id:
        resp = await client.patch(
            f"{GOOGLE_CALENDAR_API}/calendars/{calendar_id}/events/{existing_event_id}",
            headers=headers,
            json=payload,
        )
        if resp.status_code == 404:
            existing_event_id = None
        elif resp.status_code not in (200, 201):
            logger.warning("Google Calendar PATCH failed (%s): %s", resp.status_code, resp.text)
            return None

    if not existing_event_id:
        resp = await client.post(
            f"{GOOGLE_CALENDAR_API}/calendars/{calendar_id}/events",
            headers=headers,
            json=payload,
        )
        if resp.status_code not in (200, 201):
            logger.warning("Google Calendar POST failed (%s): %s", resp.status_code, resp.text)
            return None
        existing_event_id = resp.json().get("id")

    if not existing_event_id:
        return None

    await db.execute(
        text("""
            INSERT INTO calendar_events (booking_id, account_type, account_id, google_event_id, sync_status, last_synced_at)
            VALUES (:booking_id, :account_type, :account_id, :google_event_id, 'synced', CURRENT_TIMESTAMP)
            ON CONFLICT (booking_id, account_type, account_id) DO UPDATE SET
                google_event_id = EXCLUDED.google_event_id,
                sync_status = 'synced',
                last_synced_at = CURRENT_TIMESTAMP
        """),
        {
            "booking_id": str(booking["booking_id"]),
            "account_type": account_type,
            "account_id": str(account_id),
            "google_event_id": existing_event_id,
        },
    )
    await db.commit()
    return existing_event_id


async def sync_booking_accepted(booking_id: UUID) -> None:
    """Add an accepted booking to connected Google Calendars for both customer and provider."""
    try:
        async with AsyncSessionLocal() as db:
            booking = await _load_booking_event_details(booking_id, db)
            if booking is None or booking["status"] != "accepted":
                return
            async with httpx.AsyncClient(timeout=20.0) as client:
                await _upsert_google_event_for_account(booking, "customer", str(booking["customer_id"]), db, client)
                await _upsert_google_event_for_account(booking, "provider", str(booking["provider_id"]), db, client)
    except Exception:
        logger.exception("Calendar sync failed on booking acceptance for %s", booking_id)


async def sync_booking_rescheduled(booking_id: UUID) -> None:
    """Update existing Google Calendar events when a booking is rescheduled."""
    try:
        async with AsyncSessionLocal() as db:
            booking = await _load_booking_event_details(booking_id, db)
            if booking is None:
                return
            existing_rows = (
                await db.execute(
                    text("SELECT account_type, account_id FROM calendar_events WHERE booking_id = :booking_id"),
                    {"booking_id": str(booking_id)},
                )
            ).mappings().all()
            if not existing_rows:
                return
            async with httpx.AsyncClient(timeout=20.0) as client:
                for row in existing_rows:
                    await _upsert_google_event_for_account(
                        booking, row["account_type"], str(row["account_id"]), db, client
                    )
    except Exception:
        logger.exception("Calendar sync failed on booking reschedule for %s", booking_id)


async def remove_booking_from_calendars(booking_id: UUID) -> None:
    """Remove Google Calendar events when a booking is cancelled."""
    try:
        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    text("""
                        SELECT ce.id, ce.account_type, ce.account_id, ce.google_event_id,
                               cc.id AS conn_id, cc.access_token, cc.refresh_token, cc.token_expires_at, cc.calendar_id
                        FROM calendar_events ce
                        LEFT JOIN calendar_connections cc
                            ON cc.account_type = ce.account_type AND cc.account_id = ce.account_id
                        WHERE ce.booking_id = :booking_id
                    """),
                    {"booking_id": str(booking_id)},
                )
            ).mappings().all()
            if not rows:
                return

            async with httpx.AsyncClient(timeout=20.0) as client:
                for row in rows:
                    if row["access_token"]:
                        token = await _ensure_valid_access_token(
                            {
                                "id": row["conn_id"],
                                "access_token": row["access_token"],
                                "refresh_token": row["refresh_token"],
                                "token_expires_at": row["token_expires_at"],
                            },
                            db,
                            client,
                        )
                        if token:
                            cal_id = row["calendar_id"] or "primary"
                            await client.delete(
                                f"{GOOGLE_CALENDAR_API}/calendars/{cal_id}/events/{row['google_event_id']}",
                                headers={"Authorization": f"Bearer {token}"},
                            )

            await db.execute(
                text("DELETE FROM calendar_events WHERE booking_id = :booking_id"),
                {"booking_id": str(booking_id)},
            )
            await db.commit()
    except Exception:
        logger.exception("Calendar event removal failed on booking cancel for %s", booking_id)


async def sync_single_booking_for_user(
    booking_id: UUID,
    account_type: str,
    account_id: str,
    db: AsyncSession,
) -> dict:
    """Manually sync one accepted booking to the authenticated user's connected Google Calendar."""
    booking = await _load_booking_event_details(booking_id, db)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found.")

    owner_id = str(booking["customer_id"]) if account_type == "customer" else str(booking["provider_id"])
    if owner_id != str(account_id):
        raise HTTPException(status_code=403, detail="You do not have access to this booking.")

    if booking["status"] != "accepted":
        raise HTTPException(status_code=409, detail="Only accepted bookings can be synced to Google Calendar.")

    status_info = await get_calendar_status(account_type, account_id, db)
    if not status_info["connected"]:
        raise HTTPException(status_code=400, detail="Please connect your Google Calendar first.")

    async with httpx.AsyncClient(timeout=20.0) as client:
        event_id = await _upsert_google_event_for_account(booking, account_type, account_id, db, client)

    if not event_id:
        raise HTTPException(status_code=502, detail="Failed to sync booking to Google Calendar.")

    return {
        "booking_id": booking_id,
        "synced": True,
        "google_event_id": event_id,
        "message": "Booking synced to Google Calendar.",
    }


async def sync_all_accepted_for_user(account_type: str, account_id: str, db: AsyncSession) -> dict:
    """Sync all upcoming accepted bookings for the authenticated user."""
    status_info = await get_calendar_status(account_type, account_id, db)
    if not status_info["connected"]:
        raise HTTPException(status_code=400, detail="Please connect your Google Calendar first.")

    role_col = "customer_id" if account_type == "customer" else "provider_id"
    booking_ids = (
        await db.execute(
            text(f"""
                SELECT booking_id
                FROM bookings
                WHERE {role_col} = :account_id
                  AND status = 'accepted'
                  AND appointment_date >= (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Dhaka')::date
            """),
            {"account_id": str(account_id)},
        )
    ).scalars().all()

    synced_count = 0
    async with httpx.AsyncClient(timeout=20.0) as client:
        for bid in booking_ids:
            booking = await _load_booking_event_details(bid, db)
            if booking:
                event_id = await _upsert_google_event_for_account(booking, account_type, account_id, db, client)
                if event_id:
                    synced_count += 1

    return {
        "synced_count": synced_count,
        "message": f"Synced {synced_count} accepted appointment(s) to Google Calendar.",
    }
