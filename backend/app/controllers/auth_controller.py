from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.core.security import (
    hash_password,
    create_access_token,
    create_refresh_token,
    hash_refresh_token,
)
from app.config import settings
from app.schemas.auth_schema import (
    CustomerSignup,
    ProviderSignup,
)


async def _register_account(
    db: AsyncSession,
    role: str,
    name: str,
    email: str,
    password: str,
    phone_no: str | None,
    address: str | None,
    bio: str | None = None,
):
    table = "customers" if role == "customer" else "providers"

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
        password_hash = hash_password(password)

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

        user_id = str(account_result.scalar_one())

        # Generate a refresh token.
        refresh_token = create_refresh_token()
        refresh_hash = hash_refresh_token(refresh_token)

        # Calculate refresh-token expiration.
        expires_at = datetime.now(timezone.utc) + timedelta(
            days=settings.refresh_token_expire_days
        )

        # Create a session belonging to the correct account type.
        session_result = await db.execute(
            text("""
                INSERT INTO sessions (
                    customer_id,
                    provider_id,
                    refresh_token_hash,
                    expires_at
                )
                VALUES (
                    :customer_id,
                    :provider_id,
                    :refresh_token_hash,
                    :expires_at
                )
                RETURNING session_id
            """),
            {
                "customer_id": user_id if role == "customer" else None,
                "provider_id": user_id if role == "provider" else None,
                "refresh_token_hash": refresh_hash,
                "expires_at": expires_at,
            },
        )

        session_id = str(session_result.scalar_one())

        await db.commit()

        # Generate the access token after the session is created.
        access_token = create_access_token(
            user_id=user_id,
            role=role,
            session_id=session_id,
        )

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
        }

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