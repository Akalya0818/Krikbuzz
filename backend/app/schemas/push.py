from __future__ import annotations

import re
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

_MATCH_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class PushConfigResponse(BaseModel):
    enabled: bool
    vapidPublicKey: str | None = None


class PushSubscriptionKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")

    p256dh: str = Field(min_length=10, max_length=512)
    auth: str = Field(min_length=8, max_length=256)


class PushSubscriptionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    endpoint: str = Field(min_length=10, max_length=2048)
    keys: PushSubscriptionKeys

    @field_validator("endpoint")
    @classmethod
    def validate_endpoint_url(cls, value: str) -> str:
        trimmed = value.strip()
        parsed = urlparse(trimmed)
        if parsed.scheme == "https" and parsed.netloc:
            return trimmed
        # Allow localhost http ONLY for automated local tests.
        if parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"):
            return trimmed
        raise ValueError("Push subscription endpoint must be a valid HTTPS URL.")


class PushSubscriptionItem(BaseModel):
    id: str
    endpointHost: str
    enabled: bool
    createdAt: str


class PushSubscriptionListResponse(BaseModel):
    subscriptions: list[PushSubscriptionItem]


class NotificationPreferencesModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    wickets: bool = True
    inningsComplete: bool = True
    matchComplete: bool = True
    mutedMatches: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("mutedMatches")
    @classmethod
    def validate_match_ids(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in values:
            mid = raw.strip()
            if not _MATCH_ID_RE.match(mid):
                raise ValueError(f"Invalid match ID: {mid!r}")
            if mid not in seen:
                cleaned.append(mid)
                seen.add(mid)
        return cleaned
