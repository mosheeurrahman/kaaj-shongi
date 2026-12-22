from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import (
    ACCOUNT_TABLES,
    SESSION_OWNER_COLUMNS,
    AuthRole,
    create_access_token,
    create_refresh_token,
    hash_password,
    hash_refresh_token,
    run_password_task,
    verify_password,
)


def _tokens(
    user_id: UUID, session_id: UUID, role: AuthRole, refresh_token: str, customer_name: str | None,
) -> dict[str, str]:
    return {
        "access_token": create_access_token(
            user_id=str(user_id), role=role, session_id=str(session_id), customer_name=customer_name,
        ),
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


def _session_scope(roles: tuple[AuthRole, ...]) -> str:
    return " OR ".join(f"{SESSION_OWNER_COLUMNS[role]} IS NOT NULL" for role in roles)


async def create_session(db: AsyncSession, user_id: UUID, role: AuthRole) -> dict[str, str]:
    """Create a session and commit it with any pending account registration."""
    refresh_token = create_refresh_token()
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days)
    owner_column = SESSION_OWNER_COLUMNS[role]
    result = await db.execute(
        text(f"""
            INSERT INTO sessions ({owner_column}, refresh_token_hash, expires_at)
            VALUES (:user_id, :refresh_hash, :expires_at)
            RETURNING session_id, (SELECT name FROM customers WHERE id = sessions.customer_id) AS customer_name
        """),
        {"user_id": user_id, "refresh_hash": hash_refresh_token(refresh_token), "expires_at": expires_at},
    )
    session_id, customer_name = result.one()
    await db.commit()
    return _tokens(user_id, session_id, role, refresh_token, customer_name)


async def register_account(
    db: AsyncSession,
    role: Literal["customer", "provider"],
    name: str,
    email: str,
    password: str,
    phone_no: str | None,
    address: str,
    latitude: float,
    longitude: float,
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
                        latitude, longitude, address
                    )
                    VALUES (
                        :name,
                        :email,
                        :password_hash,
                        :phone_no,
                        :latitude, :longitude, :address
                    )
                    RETURNING id
                """),
                {
                    "name": name,
                    "email": email,
                    "password_hash": password_hash,
                    "phone_no": phone_no,
                    "address": address,
                    "latitude": latitude,
                    "longitude": longitude,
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
                        latitude, longitude, address,
                        bio
                    )
                    VALUES (
                        :name,
                        :email,
                        :password_hash,
                        :phone_no,
                        :latitude, :longitude, :address,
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
                    "latitude": latitude,
                    "longitude": longitude,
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


async def login(db: AsyncSession, role: AuthRole, email: str, password: str) -> dict[str, str]:
    table = ACCOUNT_TABLES[role]
    result = await db.execute(
        text(f"SELECT id, password_hash FROM {table} WHERE LOWER(email) = LOWER(:email)"),
        {"email": email},
    )
    account = result.mappings().one_or_none()
    if account is None or not await run_password_task(verify_password, password, account["password_hash"]):
        raise HTTPException(401, "Invalid email or password.")
    return await create_session(db, account["id"], role)


async def refresh_session(
    db: AsyncSession, refresh_token: str, *, roles: tuple[AuthRole, ...],
) -> dict[str, str]:
    scope = _session_scope(roles)
    try:
        result = await db.execute(
            text(f"""
                SELECT session_id, customer_id, provider_id, admin_id, expires_at,
                       (SELECT name FROM customers WHERE id = sessions.customer_id) AS customer_name
                FROM sessions
                WHERE refresh_token_hash = :token_hash AND ({scope})
                  AND expires_at > clock_timestamp()
                FOR UPDATE
            """),
            {"token_hash": hash_refresh_token(refresh_token)},
        )
        session = result.mappings().one_or_none()
        now = datetime.now(timezone.utc)
        if session is None or session["expires_at"] <= now:
            raise HTTPException(401, "Invalid or expired refresh token.")

        role = next(role for role in roles if session[SESSION_OWNER_COLUMNS[role]] is not None)
        new_refresh_token = create_refresh_token()
        await db.execute(
            text("""
                UPDATE sessions
                SET refresh_token_hash = :new_hash, expires_at = :expires_at
                WHERE session_id = :session_id
            """),
            {
                "new_hash": hash_refresh_token(new_refresh_token),
                "expires_at": now + timedelta(days=settings.refresh_token_expire_days),
                "session_id": session["session_id"],
            },
        )
        await db.commit()
        return _tokens(
            session[SESSION_OWNER_COLUMNS[role]], session["session_id"], role, new_refresh_token, session["customer_name"],
        )
    except HTTPException:
        await db.rollback()
        raise


async def logout_session(
    db: AsyncSession, refresh_token: str, *, roles: tuple[AuthRole, ...], require_unexpired: bool = False,
) -> dict[str, str]:
    scope = _session_scope(roles)
    expiry_condition = "AND expires_at > clock_timestamp()" if require_unexpired else ""
    try:
        result = await db.execute(
            text(f"""
                DELETE FROM sessions
                WHERE refresh_token_hash = :token_hash AND ({scope}) {expiry_condition}
                RETURNING session_id
            """),
            {"token_hash": hash_refresh_token(refresh_token)},
        )
        if result.scalar_one_or_none() is None:
            raise HTTPException(401, "Invalid refresh token or session already logged out.")
        await db.commit()
        return {"message": "Successfully logged out."}
    except HTTPException:
        await db.rollback()
        raise


async def get_admin_profile(db: AsyncSession, admin_id: UUID) -> dict[str, str]:
    result = await db.execute(text("SELECT name, email FROM admins WHERE id = :id"), {"id": admin_id})
    profile = result.mappings().one_or_none()
    if profile is None:
        raise HTTPException(401, "Session is invalid or has expired.")
    return dict(profile)
