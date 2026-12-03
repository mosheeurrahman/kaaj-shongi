
from datetime import datetime, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.core.security import decode_access_token


bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
    db: AsyncSession = Depends(get_db),
):
    # Check whether an Authorization header was provided.
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Decode and validate the JWT.
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Validate token claims.
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=401,
            detail="Invalid access token.",
        )

    user_id = payload.get("sub")
    session_id = payload.get("sid")
    role = payload.get("role")

    if (
        payload.get("type") != "access"
        or role not in ("customer", "provider")
        or not user_id
        or not session_id
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid access token claims.",
        )

    # Verify that the session still exists and belongs to this user.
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

    active_session = result.scalar_one_or_none()

    if active_session is None:
        raise HTTPException(
            status_code=401,
            detail="Session is invalid or has expired.",
        )

    return {
        "user_id": user_id,
        "role": role,
        "session_id": session_id,
    }
