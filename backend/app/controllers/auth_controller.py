from typing import Literal

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import ACCOUNT_TABLES, MEMBER_ROLES, hash_password, run_password_task
from app.schemas.auth_schema import CustomerSignup, LoginRequest, LogoutRequest, ProviderSignup, RefreshRequest
from app.services.auth_service import create_session, login, logout_session, refresh_session


async def _register_account(
    db: AsyncSession,
    role: Literal["customer", "provider"],
    name: str,
    email: str,
    password: str,
    phone_no: str | None,
    address: str | None,
    bio: str | None = None,
):
    table = ACCOUNT_TABLES[role]

    try:
        # Check whether this email already exists for this account type.
        result = await db.execute(
            text(f"""
                SELECT id
                FROM {table}
                WHERE LOWER(email) = LOWER(:email)
            """),
            {"email": email},
        )

        if result.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists.",
            )

        # Hash the password before storing it.
        password_hash = await run_password_task(hash_password, password)

        # Insert the account.
        if role == "customer":
            account_result = await db.execute(
                text("""
                    INSERT INTO customers (
                        name,
                        email,
                        password_hash,
                        phone_no,
                        address
                    )
                    VALUES (
                        :name,
                        :email,
                        :password_hash,
                        :phone_no,
                        :address
                    )
                    RETURNING id
                """),
                {
                    "name": name,
                    "email": email,
                    "password_hash": password_hash,
                    "phone_no": phone_no,
                    "address": address,
                },
            )

        else:
            account_result = await db.execute(
                text("""
                    INSERT INTO providers (
                        name,
                        email,
                        password_hash,
                        phone_no,
                        address,
                        bio
                    )
                    VALUES (
                        :name,
                        :email,
                        :password_hash,
                        :phone_no,
                        :address,
                        :bio
                    )
                    RETURNING id
                """),
                {
                    "name": name,
                    "email": email,
                    "password_hash": password_hash,
                    "phone_no": phone_no,
                    "address": address,
                    "bio": bio,
                },
            )

        return await create_session(db, account_result.scalar_one(), role)

    except HTTPException:
        await db.rollback()
        raise

    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists.",
        )


async def signup_customer(
    data: CustomerSignup,
    db: AsyncSession,
):
    return await _register_account(
        db=db,
        role="customer",
        name=data.name,
        email=str(data.email),
        password=data.password,
        phone_no=data.phone_no,
        address=data.address,
    )


async def signup_provider(
    data: ProviderSignup,
    db: AsyncSession,
):
    return await _register_account(
        db=db,
        role="provider",
        name=data.name,
        email=str(data.email),
        password=data.password,
        phone_no=data.phone_no,
        address=data.address,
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
