from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

_REDACT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"\b(?:sk|gsk)[_-][A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_\-]{20,}\b"),
)


def redact_secrets(text: str) -> str:
    """Scrub bearer tokens and API-key patterns from log strings."""
    cleaned = _REDACT_PATTERNS[0].sub(r"\1[REDACTED]", text)
    for pattern in _REDACT_PATTERNS[1:]:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


class JsonFormatter(logging.Formatter):
    """Structured single-line JSON log formatter with basic secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
            "request_id": request_id_ctx.get(),
        }
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
