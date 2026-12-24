from __future__ import annotations

import hashlib
import math
import struct
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.models import ChatMessage, Match, User, WSOutbox
from app.schemas.chat import ChatHistoryResponse, ChatMessageItem
from app.services.events import to_utc_iso

CHAT_RATE_LIMIT_MAX = 5
CHAT_RATE_LIMIT_WINDOW_SECONDS = 10


class ChatMatchNotFoundError(LookupError):
    """Raised when the requested match does not exist."""


class ChatRateLimitError(RuntimeError):
    """Raised when a user exceeds 5 messages / 10s in a match (HTTP 429)."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(f"Rate limit exceeded. Try again in {retry_after_seconds}s.")
        self.retry_after_seconds = max(1, int(retry_after_seconds))


class ChatModerationRejectedError(RuntimeError):
    """Raised when AI moderation rejects an abusive message (HTTP 422)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ChatModerationUnavailableError(RuntimeError):
    """Raised on provider outage, timeout, or invalid structured output (HTTP 503)."""


@dataclass(frozen=True, slots=True)
class ModerationDecision:
    """Result returned by a ModerationHook (status='approved' or 'rejected' in M10+)."""

    status: str
    reason: str | None


ModerationHook = Callable[[str], ModerationDecision]


def fail_closed_moderation_seam(_text: str) -> ModerationDecision:
    """Default fail-closed hook if no moderator is wired (never approves unmoderated text)."""
    raise ChatModerationUnavailableError(
        "Chat moderation is temporarily unavailable. Please try again."
    )


def compute_chat_rate_limit_lock_key(match_id: str, user_id: UUID) -> int:
    """Derive a deterministic signed 64-bit PG advisory lock key per (match, user)."""
    digest = hashlib.blake2b(
        f"krikbuzz:chat_rl:{match_id}:{user_id}".encode(),
        digest_size=8,
    ).digest()
    return struct.unpack(">q", digest)[0]


def _to_chat_message_item(msg: ChatMessage, display_name: str) -> ChatMessageItem:
    return ChatMessageItem(
        id=str(msg.id),
        matchId=msg.match_id,
        userId=str(msg.user_id),
        name=display_name,
        text=msg.text,
        createdAt=to_utc_iso(msg.created_at),
    )


def _enforce_rate_limit_in_tx(
    db: Session,
    *,
    match_id: str,
    user_id: UUID,
    rate_limit_max: int,
    rate_limit_window_seconds: int,
) -> None:
    """Serialize on (match_id, user_id) and enforce rolling window using PG server time."""
    lock_key = compute_chat_rate_limit_lock_key(match_id, user_id)
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_key})

    db_now = db.execute(select(func.now())).scalar_one()
    window_start = db_now - timedelta(seconds=rate_limit_window_seconds)
    recent_timestamps = (
        db.execute(
            select(ChatMessage.created_at)
            .where(
                ChatMessage.match_id == match_id,
                ChatMessage.user_id == user_id,
                ChatMessage.created_at > window_start,
            )
            .order_by(ChatMessage.created_at.asc())
        )
        .scalars()
        .all()
    )
    if len(recent_timestamps) >= rate_limit_max:
        oldest = recent_timestamps[len(recent_timestamps) - rate_limit_max]
        elapsed = (db_now - oldest).total_seconds()
        remaining = max(1, math.ceil(rate_limit_window_seconds - elapsed))
        raise ChatRateLimitError(retry_after_seconds=remaining)


def post_chat_message(
    db: Session,
    *,
    match_id: str,
    user: User,
    text_content: str,
    moderation_hook: ModerationHook = fail_closed_moderation_seam,
    rate_limit_max: int = CHAT_RATE_LIMIT_MAX,
    rate_limit_window_seconds: int = CHAT_RATE_LIMIT_WINDOW_SECONDS,
) -> ChatMessageItem:
    """Two short DB transactions around the external LLM call (no lock held over HTTP).

    1. Tx 1: verify match (404) + advisory-locked sliding-window check (429, 0 LLM calls).
    2. Outside DB tx: run fail-closed moderation hook (503 on error, zero DB rows).
    3. Tx 2: re-verify rate limit under advisory lock, then:
       - rejected -> persist moderation_status='rejected' (NO ws_outbox row), commit, raise 422.
       - approved -> persist moderation_status='approved' + ws_outbox row atomically, commit.
    """
    # --- Tx 1: pre-check match + rate limit before spending any LLM tokens ---
    try:
        match_exists = db.execute(select(Match.id).where(Match.id == match_id)).scalar_one_or_none()
        if match_exists is None:
            raise ChatMatchNotFoundError(f"Match '{match_id}' not found.")

        _enforce_rate_limit_in_tx(
            db,
            match_id=match_id,
            user_id=user.id,
            rate_limit_max=rate_limit_max,
            rate_limit_window_seconds=rate_limit_window_seconds,
        )
        # Release xact lock before external HTTP call so DB connections are never pinned.
        db.commit()
    except Exception:
        db.rollback()
        raise

    # --- External moderation step (fail closed: any failure writes zero DB/outbox rows) ---
    try:
        decision = moderation_hook(text_content)
    except (ChatModerationUnavailableError, ChatModerationRejectedError):
        raise
    except Exception as exc:
        raise ChatModerationUnavailableError(
            "Chat moderation is temporarily unavailable. Please try again."
        ) from exc

    if decision.status not in ("approved", "rejected"):
        raise ChatModerationUnavailableError(
            "Chat moderation returned an invalid decision. Please try again."
        )

    # --- Tx 2: re-check rate limit & persist deterministically ---
    try:
        _enforce_rate_limit_in_tx(
            db,
            match_id=match_id,
            user_id=user.id,
            rate_limit_max=rate_limit_max,
            rate_limit_window_seconds=rate_limit_window_seconds,
        )

        msg = ChatMessage(
            match_id=match_id,
            user_id=user.id,
            text=text_content,
            moderation_status=decision.status,
            moderation_reason=(decision.reason[:240] if decision.reason else None),
        )
        db.add(msg)
        db.flush()

        if decision.status == "rejected":
            # Persist audit record as 'rejected', NEVER insert a publishable ws_outbox event.
            db.commit()
            raise ChatModerationRejectedError(
                "Message rejected by moderation for violating community guidelines."
            )

        item = _to_chat_message_item(msg, user.name)
        db.execute(
            pg_insert(WSOutbox)
            .values(
                match_id=match_id,
                idempotency_key=f"chat:{msg.id}",
                seq=None,
                event_type="chat",
                payload={
                    "type": "chat",
                    "message": item.model_dump(),
                },
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )
        db.commit()
        return item
    except ChatModerationRejectedError:
        # Rejected record already committed intentionally; re-raise for HTTP 422.
        raise
    except Exception:
        db.rollback()
        raise


def get_match_chat_history(
    db: Session,
    *,
    match_id: str,
    limit: int = 50,
) -> ChatHistoryResponse:
    """Public: return the latest `limit` non-rejected messages in ascending chronological order."""
    match_exists = db.execute(select(Match.id).where(Match.id == match_id)).scalar_one_or_none()
    if match_exists is None:
        raise ChatMatchNotFoundError(f"Match '{match_id}' not found.")

    rows = db.execute(
        select(ChatMessage, User.name)
        .join(User, User.id == ChatMessage.user_id)
        .where(
            ChatMessage.match_id == match_id,
            ChatMessage.moderation_status != "rejected",
        )
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
        .limit(limit)
    ).all()

    messages = [_to_chat_message_item(msg, display_name) for msg, display_name in reversed(rows)]
    return ChatHistoryResponse(matchId=match_id, messages=messages)
