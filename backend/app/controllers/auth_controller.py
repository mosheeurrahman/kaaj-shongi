from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    hash_refresh_token,
)
from app.config import settings
from app.schemas.auth_schema import (
    CustomerSignup,
    ProviderSignup,
    LoginRequest,
    RefreshRequest,
    LogoutRequest,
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


async def _login_account(
    db: AsyncSession,
    role: str,
    data: LoginRequest,
):
    table = "customers" if role == "customer" else "providers"

    # Find the account by email.
    result = await db.execute(
        text(f"""
            SELECT id, password_hash
            FROM {table}
            WHERE LOWER(email) = LOWER(:email)
        """),
        {"email": str(data.email)},
    )

    account = result.mappings().one_or_none()

    # Use the same error for an unknown email and wrong password.
    if account is None or not verify_password(
        data.password,
        account["password_hash"],
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password.",
        )

    user_id = str(account["id"])

    # Generate a new refresh token.
    refresh_token = create_refresh_token()
    refresh_hash = hash_refresh_token(refresh_token)

    expires_at = datetime.now(timezone.utc) + timedelta(
        days=settings.refresh_token_expire_days
    )

    # Create a new session for this account.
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


async def login_customer(
    data: LoginRequest,
    db: AsyncSession,
):
    return await _login_account(
        db=db,
        role="customer",
        data=data,
    )


async def login_provider(
    data: LoginRequest,
    db: AsyncSession,
):
    return await _login_account(
        db=db,
        role="provider",
        data=data,
    )



async def refresh_access_token(
    data: RefreshRequest,
    db: AsyncSession,
):
    old_hash = hash_refresh_token(data.refresh_token)
    now = datetime.now(timezone.utc)

    try:
        # Find and lock the session while rotating its token.
        result = await db.execute(
            text("""
                SELECT
                    session_id,
                    customer_id,
                    provider_id
                FROM sessions
                WHERE refresh_token_hash = :token_hash
                  AND expires_at > :now
                FOR UPDATE
            """),
            {
                "token_hash": old_hash,
                "now": now,
            },
        )

        session = result.mappings().one_or_none()

        if session is None:
            raise HTTPException(
                status_code=401,
                detail="Invalid or expired refresh token.",
            )

        # Identify the account associated with the session.
        if session["customer_id"] is not None:
            user_id = str(session["customer_id"])
            role = "customer"

        elif session["provider_id"] is not None:
            user_id = str(session["provider_id"])
            role = "provider"

        else:
            raise HTTPException(
                status_code=401,
                detail="This session cannot refresh authentication.",
            )

        # Generate a replacement refresh token.
        new_refresh_token = create_refresh_token()
        new_refresh_hash = hash_refresh_token(new_refresh_token)

        new_expires_at = now + timedelta(
            days=settings.refresh_token_expire_days
        )

        # Replace the old hash.
        await db.execute(
            text("""
                UPDATE sessions
                SET refresh_token_hash = :new_hash,
                    expires_at = :expires_at
                WHERE session_id = :session_id
            """),
            {
                "new_hash": new_refresh_hash,
                "expires_at": new_expires_at,
                "session_id": session["session_id"],
            },
        )

        await db.commit()

        new_access_token = create_access_token(
            user_id=user_id,
            role=role,
            session_id=str(session["session_id"]),
        )

        return {
            "access_token": new_access_token,
            "refresh_token": new_refresh_token,
            "token_type": "bearer",
        }

    except HTTPException:
        await db.rollback()
        raise




async def logout_account(
    data: LogoutRequest,
    db: AsyncSession,
):
    token_hash = hash_refresh_token(data.refresh_token)

    try:
        result = await db.execute(
            text("""
                DELETE FROM sessions
                WHERE refresh_token_hash = :token_hash
                RETURNING session_id
            """),
            {"token_hash": token_hash},
        )

        session_id = result.scalar_one_or_none()

        if session_id is None:
            raise HTTPException(
                status_code=401,
                detail="Invalid refresh token or session already logged out.",
            )

        await db.commit()

        return {
            "message": "Successfully logged out."
        }

    except HTTPException:
        await db.rollback()
        raise
