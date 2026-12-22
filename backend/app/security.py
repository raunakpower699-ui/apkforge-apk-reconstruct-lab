"""Password hashing (Argon2id), JWT access tokens and refresh token storage."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from .config import settings
from .errors import ErrorCode, LabError

_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise LabError(ErrorCode.FORBIDDEN, "Password must be at least 8 characters.", status=422)
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_access_token(user_id: str, email: str) -> tuple[str, int]:
    expires_in = settings.access_token_ttl_seconds
    payload = {
        "sub": user_id,
        "email": email,
        "type": "access",
        "iat": int(_now().timestamp()),
        "exp": int((_now() + timedelta(seconds=expires_in)).timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, expires_in


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise LabError(ErrorCode.TOKEN_EXPIRED, status=401) from exc
    except jwt.InvalidTokenError as exc:
        raise LabError(ErrorCode.TOKEN_INVALID, status=401) from exc
    if payload.get("type") != "access":
        raise LabError(ErrorCode.TOKEN_INVALID, status=401)
    return payload


def new_refresh_token() -> tuple[str, str]:
    """Returns (raw token, sha256 hash to persist). The raw value never touches the DB."""
    raw = secrets.token_urlsafe(48)
    return raw, hashlib.sha256(raw.encode()).hexdigest()


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def refresh_expiry() -> datetime:
    return _now() + timedelta(seconds=settings.refresh_token_ttl_seconds)


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)
