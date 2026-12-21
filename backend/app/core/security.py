from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from jwt.exceptions import PyJWTError

from app.core.config import Settings

_HASHER = PasswordHasher(type=Type.ID)
_DUMMY_HASH = _HASHER.hash("krikbuzz-dummy-verification-sentinel-never-matches")


class TokenValidationError(Exception):
    """Raised when a JWT access token is missing required claims or invalid."""


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(plain_password: str) -> str:
    return _HASHER.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return _HASHER.verify(hashed_password, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def needs_rehash(hashed_password: str) -> bool:
    return _HASHER.check_needs_rehash(hashed_password)


def verify_dummy_password(plain_password: str) -> None:
    """Execute a real Argon2id verify when a login email does not exist."""
    verify_password(plain_password, _DUMMY_HASH)


def create_access_token(user_id: UUID, settings: Settings) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: Settings) -> UUID:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": ["sub", "iat", "exp", "iss", "aud"]},
        )
        sub = payload.get("sub")
        if not isinstance(sub, str):
            raise TokenValidationError("Invalid subject claim.")
        return UUID(sub)
    except (PyJWTError, ValueError) as exc:
        raise TokenValidationError("Invalid or expired token.") from exc
