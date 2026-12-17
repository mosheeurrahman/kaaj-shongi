# Feature 2.1: Calendar Synchronization — Member 4 (Fuad)

from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import calendar_sync_service


async def get_status(current_user: dict, db: AsyncSession) -> dict:
    return await calendar_sync_service.get_calendar_status(
        current_user["role"], current_user["user_id"], db
    )


def get_google_connect_url(current_user: dict) -> dict:
    url = calendar_sync_service.build_google_connect_url(
        current_user["role"], current_user["user_id"]
    )
    return {"auth_url": url}


async def google_oauth_callback(
    code: str | None, state: str | None, error: str | None, db: AsyncSession
) -> str:
    return await calendar_sync_service.handle_google_callback(code, state, error, db)


async def disconnect_google(current_user: dict, db: AsyncSession) -> dict:
    return await calendar_sync_service.disconnect_google_calendar(
        current_user["role"], current_user["user_id"], db
    )


async def list_appointments(
    current_user: dict,
    db: AsyncSession,
    month: str | None = None,
    include_past: bool = False,
) -> dict:
    return await calendar_sync_service.get_personal_appointments(
        current_user["role"], current_user["user_id"], db, month=month, include_past=include_past
    )


async def sync_booking(booking_id: UUID, current_user: dict, db: AsyncSession) -> dict:
    return await calendar_sync_service.sync_single_booking_for_user(
        booking_id, current_user["role"], current_user["user_id"], db
    )


async def sync_all(current_user: dict, db: AsyncSession) -> dict:
    return await calendar_sync_service.sync_all_for_user(
        current_user["role"], current_user["user_id"], db
    )


sync_all_accepted = sync_all
