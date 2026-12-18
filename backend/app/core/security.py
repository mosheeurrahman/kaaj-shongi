import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from app.config import settings
from pwdlib import PasswordHash


password_hash = PasswordHash.recommended()

AuthRole = Literal["customer", "provider", "admin"]
MEMBER_ROLES: tuple[AuthRole, ...] = ("customer", "provider")
ADMIN_ROLES: tuple[AuthRole, ...] = ("admin",)
ACCOUNT_TABLES = {"customer": "customers", "provider": "providers", "admin": "admins"}
SESSION_OWNER_COLUMNS = {role: f"{role}_id" for role in ACCOUNT_TABLES}


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(
    plain_password: str,
    hashed_password: str
) -> bool:
    return password_hash.verify(plain_password, hashed_password)

def create_access_token(
    user_id: str,
    role: str,
    session_id: str
) -> str:
    now = datetime.now(timezone.utc)

    payload = {
        "sub": user_id,
        "role": role,
        "sid": session_id,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(
            minutes=settings.access_token_expire_minutes
        ),
    }

    return jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> dict:
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )

def create_booking_quote_token(
    claims: dict,
    expires_in_minutes: int = 10,
) -> tuple[str, datetime]:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=expires_in_minutes)

    payload = {
        **claims,
        "type": "booking_quote",
        "iat": now,
        "exp": expires_at,
    }

    token = jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )

    return token, expires_at


def decode_booking_quote_token(token: str) -> dict:
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )


def create_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()
