from datetime import datetime, timezone
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.core.security import decode_access_token


bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    if credentials is None:
        raise HTTPException(401, "Authentication required.", headers={"WWW-Authenticate": "Bearer"})

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid or expired access token.", headers={"WWW-Authenticate": "Bearer"})

    if not isinstance(payload, dict):
        raise HTTPException(401, "Invalid access token.")

    role = payload.get("role")

    if payload.get("type") != "access" or role not in ("customer", "provider"):
        raise HTTPException(401, "Invalid access token claims.")

    try:
        user_id = UUID(payload["sub"])
        session_id = UUID(payload["sid"])
    except (ValueError, TypeError, KeyError):
        raise HTTPException(401, "Invalid UUID claims in access token.")

    if role == "customer":
        account_condition = "customer_id = :user_id"
    else:
        account_condition = "provider_id = :user_id"

    result = await db.execute(
        text(f"""
            SELECT session_id
            FROM sessions
            WHERE session_id = :session_id
              AND {account_condition}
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