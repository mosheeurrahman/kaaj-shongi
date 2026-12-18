from datetime import datetime, timezone
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.core.security import ADMIN_ROLES, MEMBER_ROLES, SESSION_OWNER_COLUMNS, AuthRole, decode_access_token


bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    if credentials is None:
        raise HTTPException(401, "Authentication required.", headers={"WWW-Authenticate": "Bearer"})

    return await verify_access_session(credentials.credentials, db)


async def verify_access_session(access_token: str, db: AsyncSession) -> dict:
    """Verify a customer or provider token for the existing member APIs and streams."""
    return await _verify_role_session(access_token, db, MEMBER_ROLES)


async def get_current_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if credentials is None:
        raise HTTPException(401, "Authentication required.", headers={"WWW-Authenticate": "Bearer"})

    return await _verify_role_session(credentials.credentials, db, ADMIN_ROLES)


async def _verify_role_session(access_token: str, db: AsyncSession, roles: tuple[AuthRole, ...]) -> dict:
    try:
        payload = decode_access_token(access_token)
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid or expired access token.", headers={"WWW-Authenticate": "Bearer"})

    if not isinstance(payload, dict):
        raise HTTPException(401, "Invalid access token.")

    role = payload.get("role")

    if payload.get("type") != "access" or role not in roles or "exp" not in payload:
        raise HTTPException(401, "Invalid access token claims.")

    subject = payload.get("sub")
    session = payload.get("sid")
    if not isinstance(subject, str) or not isinstance(session, str):
        raise HTTPException(401, "Invalid UUID claims in access token.")

    try:
        user_id = UUID(subject)
        session_id = UUID(session)
    except ValueError:
        raise HTTPException(401, "Invalid UUID claims in access token.")

    owner_column = SESSION_OWNER_COLUMNS[role]

    result = await db.execute(
        text(f"""
            SELECT session_id
            FROM sessions
            WHERE session_id = :session_id
              AND {owner_column} = :user_id
              AND expires_at > :now
        """),
        {
            "session_id": session_id,
            "user_id": user_id,
            "now": datetime.now(timezone.utc),
        },
    )

    if result.scalar_one_or_none() is None:
        raise HTTPException(401, "Session is invalid or has expired.")
    await db.rollback()
    return {
        "user_id": user_id,
        "role": role,
        "session_id": session_id,
    }
