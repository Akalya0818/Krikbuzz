from __future__ import annotations

import unicodedata
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _has_invalid_control_chars(value: str) -> bool:
    for ch in value:
        if ch == "\x00":
            return True
        if unicodedata.category(ch) == "Cc" and ch not in ("\n", "\t"):
            return True
    return False


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(max_length=600)

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        if _has_invalid_control_chars(value):
            raise ValueError("Question contains null bytes or invalid control characters.")
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Question cannot be empty.")
        if len(trimmed) > 300:
            raise ValueError("Question must be at most 300 characters.")
        return trimmed


class AskResponse(BaseModel):
    answer: str
    verified: bool
    supported: bool
    evidence: dict[str, Any]
