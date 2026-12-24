from __future__ import annotations

import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _has_invalid_control_chars(value: str) -> bool:
    """Reject null bytes, ANSI/C0/C1 control chars, and DEL; allow normal whitespace."""
    for ch in value:
        if ch == "\x00":
            return True
        if unicodedata.category(ch) == "Cc" and ch not in ("\n", "\t"):
            return True
    return False


class ChatCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=1000)

    @field_validator("text")
    @classmethod
    def validate_and_trim_text(cls, value: str) -> str:
        if _has_invalid_control_chars(value):
            raise ValueError("Message contains null bytes or invalid control characters.")
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Message cannot be empty.")
        if len(trimmed) > 500:
            raise ValueError("Message must be at most 500 characters.")
        return trimmed


class ChatMessageItem(BaseModel):
    id: str
    matchId: str
    userId: str
    name: str
    text: str
    createdAt: str


class ChatHistoryResponse(BaseModel):
    matchId: str
    messages: list[ChatMessageItem]
