import asyncio
import json
from datetime import datetime, timezone
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.core.security import ADMIN_ROLES, MEMBER_ROLES, SESSION_OWNER_COLUMNS, AuthRole, decode_signed_claims


bearer_scheme = HTTPBearer(auto_error=False)
AUTH_TIMEOUT_SECONDS = 5
MAX_AUTH_MESSAGE_LENGTH = 4096


async def receive_access_token(websocket: WebSocket) -> str:
    message = await asyncio.wait_for(websocket.receive(), timeout=AUTH_TIMEOUT_SECONDS)
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect()
    raw = message.get("text")
    if raw is None or len(raw) > MAX_AUTH_MESSAGE_LENGTH:
        raise ValueError("Invalid authentication message.")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or payload.get("type") != "authenticate":
        raise ValueError("Invalid authentication message.")
    token = payload.get("access_token")
    if not isinstance(token, str) or not token:
        raise ValueError("Invalid access token.")
    return token


async def receive_socket_credentials(websocket: WebSocket) -> str | None:
    """Close malformed or timed-out handshakes. Each stream verifies the session separately."""
    try:
        return await receive_access_token(websocket)
    except (TimeoutError, ValueError, RecursionError):
        await websocket.close(code=1008)
        return None


async def auth_deadline():
    # Bound the whole operation, including pool checkout, pre-ping and lock waits.
    deadline = asyncio.timeout(20)
    try:
        async with deadline:
            yield
    except TimeoutError as exc:
        if not deadline.expired():
            raise
        raise HTTPException(503, "Authentication timed out. Please try again later.",
                            headers={"Retry-After": "10"}) from exc


async def wake_queue_after_success(request: Request):
    # Wait until the handler has committed. PostgreSQL remains the durable queue.
    yield
    wake = getattr(request.app.state, "queue_wake", None)
    if wake is not None:
        wake.set()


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
        payload = decode_signed_claims(access_token)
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
