from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import MEMBER_ROLES
from app.schemas.auth_schema import CustomerSignup, LoginRequest, LogoutRequest, ProviderSignup, RefreshRequest
from app.services.auth_service import login, logout_session, refresh_session, register_account


async def signup_customer(
    data: CustomerSignup,
    db: AsyncSession,
):
    return await register_account(
        db=db,
        role="customer",
        name=data.name,
        email=str(data.email),
        password=data.password,
        phone_no=data.phone_no,
        address=data.address,
        latitude=data.latitude,
        longitude=data.longitude,
    )


async def signup_provider(
    data: ProviderSignup,
    db: AsyncSession,
):
    return await register_account(
        db=db,
        role="provider",
        name=data.name,
        email=str(data.email),
        password=data.password,
        phone_no=data.phone_no,
        address=data.address,
        latitude=data.latitude,
        longitude=data.longitude,
        bio=data.bio,
    )


async def login_customer(data: LoginRequest, db: AsyncSession):
    return await login(db, "customer", str(data.email), data.password)


async def login_provider(data: LoginRequest, db: AsyncSession):
    return await login(db, "provider", str(data.email), data.password)


async def refresh_access_token(data: RefreshRequest, db: AsyncSession):
    return await refresh_session(db, data.refresh_token, roles=MEMBER_ROLES)


async def logout_account(data: LogoutRequest, db: AsyncSession):
    return await logout_session(db, data.refresh_token, roles=MEMBER_ROLES)
