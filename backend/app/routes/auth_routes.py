
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.dependencies import auth_deadline, get_current_user

from app.database import get_db
from app.schemas.auth_schema import (
    CustomerSignup,
    ProviderSignup,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
    LogoutRequest,
)
from app.controllers.auth_controller import (
    signup_customer,
    signup_provider,
    login_customer,
    login_provider,
    refresh_access_token,
    logout_account,
)

router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"],
    dependencies=[Depends(auth_deadline, scope="function")],
)


@router.post(
    "/customer/signup",
    response_model=TokenResponse,
    status_code=201,
)
async def customer_signup(
    data: CustomerSignup,
    db: AsyncSession = Depends(get_db),
):
    return await signup_customer(data, db)


@router.post(
    "/provider/signup",
    response_model=TokenResponse,
    status_code=201,
)
async def provider_signup(
    data: ProviderSignup,
    db: AsyncSession = Depends(get_db),
):
    return await signup_provider(data, db)





@router.post(
    "/customer/login",
    response_model=TokenResponse,
)
async def customer_login(
    data: LoginRequest,
    db: AsyncSession = Depends(get_db),
):
    return await login_customer(data, db)


@router.post(
    "/provider/login",
    response_model=TokenResponse,
)
async def provider_login(
    data: LoginRequest,
    db: AsyncSession = Depends(get_db),
):
    return await login_provider(data, db)



@router.post(
    "/refresh",
    response_model=TokenResponse,
)
async def refresh_token(
    data: RefreshRequest,
    db: AsyncSession = Depends(get_db),
):
    return await refresh_access_token(data, db)




@router.post("/logout")
async def logout(
    data: LogoutRequest,
    db: AsyncSession = Depends(get_db),
):
    return await logout_account(data, db)



@router.get("/me")
async def get_my_profile(
    current_user: dict = Depends(get_current_user),
):
    return current_user
