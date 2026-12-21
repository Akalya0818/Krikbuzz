from __future__ import annotations

from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.security import normalize_email


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=320)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(max_length=120)

    @field_validator("email")
    @classmethod
    def validate_and_normalize_email(cls, value: str) -> str:
        normalized = normalize_email(value)
        try:
            result = validate_email(normalized, check_deliverability=False)
            return normalize_email(result.normalized)
        except EmailNotValidError as exc:
            raise ValueError("Invalid email address.") from exc

    @field_validator("name")
    @classmethod
    def trim_and_validate_name(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Name must not be empty.")
        return trimmed


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=320)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_login_email(cls, value: str) -> str:
        normalized = normalize_email(value)
        if not normalized:
            raise ValueError("Email must not be empty.")
        return normalized


class UserPublic(BaseModel):
    """Explicit public user schema — never exposes password_hash."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    name: str
    role: str


class AuthResponse(BaseModel):
    token: str
    user: UserPublic
