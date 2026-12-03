
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.auth_schema import (
    CustomerSignup,
    ProviderSignup,
    TokenResponse,
)
from app.controllers.auth_controller import (
    signup_customer,
    signup_provider,
)

router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"],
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
