from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import ADMIN_ROLES
from app.schemas.auth_schema import AdminLoginRequest, AdminSessionRequest
from app.schemas.booking_dispute_schema import DisputeStatus, ResolveBookingDispute
from app.schemas.booking_request_schema import BookingAccount
from app.services import refund_processing_service, refund_service
from app.services import auth_service, booking_dispute_service


async def login(data: AdminLoginRequest, db: AsyncSession):
    return await auth_service.login(db, "admin", str(data.email), data.password.get_secret_value())


async def refresh(data: AdminSessionRequest, db: AsyncSession):
    return await auth_service.refresh_session(db, data.refresh_token.get_secret_value(), roles=ADMIN_ROLES)


async def logout(data: AdminSessionRequest, db: AsyncSession):
    return await auth_service.logout_session(
        db, data.refresh_token.get_secret_value(), roles=ADMIN_ROLES, require_unexpired=True,
    )


async def get_identity(user: dict, db: AsyncSession):
    profile = await auth_service.get_admin_profile(db, user["user_id"])
    return {**user, **profile}


async def list_disputes(account: BookingAccount, status: DisputeStatus | None, page: int, limit: int):
    return await booking_dispute_service.list_admin_disputes(account, status, page=page, limit=limit)


async def get_dispute(account: BookingAccount, dispute_id: UUID, supabase):
    return await booking_dispute_service.get_admin_dispute(account, dispute_id, supabase)


async def start_review(account: BookingAccount, dispute_id: UUID, supabase):
    return await booking_dispute_service.start_dispute_review(account, dispute_id, supabase)


async def resolve_dispute(account: BookingAccount, dispute_id: UUID, body: ResolveBookingDispute, supabase):
    return await booking_dispute_service.resolve_dispute(account, dispute_id, body, supabase)


async def list_refund_requests(db, status, page, limit):
    return await refund_service.list_admin_requests(db, status, page, limit)


async def review_refund_request(request_id, account, body, db):
    return await refund_service.review_request(db, request_id, account.account_id, body)


async def process_refund_request(request_id, db):
    return await refund_processing_service.process_request(db, request_id)
