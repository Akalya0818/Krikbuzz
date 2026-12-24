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


@dataclass(frozen=True, slots=True)
class ModerationDecision:
    """Clean seam for Module 10 AI moderation.

    NOTE (M09): AI moderation is NOT implemented yet. M09 stores messages with
    status='pending' and reason='m09_unmoderated_deferred_to_m10' to satisfy
    the M02 CHECK constraint honestly without claiming AI moderation ran.
    """

    status: str
    reason: str | None


ModerationHook = Callable[[str], ModerationDecision]


def default_m09_moderation_seam(_text: str) -> ModerationDecision:
    """No-op deferral seam for M09; M10 replaces this with fail-closed AI moderation."""
    return ModerationDecision(status="pending", reason="m09_unmoderated_deferred_to_m10")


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


def post_chat_message(
    db: Session,
    *,
    match_id: str,
    user: User,
    text_content: str,
    moderation_hook: ModerationHook = default_m09_moderation_seam,
    rate_limit_max: int = CHAT_RATE_LIMIT_MAX,
    rate_limit_window_seconds: int = CHAT_RATE_LIMIT_WINDOW_SECONDS,
) -> ChatMessageItem:
    """Validate, rate-limit, persist message + outbox event in one atomic PG transaction."""
    try:
        # 1. Confirm match exists (404).
        match_exists = db.execute(select(Match.id).where(Match.id == match_id)).scalar_one_or_none()
        if match_exists is None:
            raise ChatMatchNotFoundError(f"Match '{match_id}' not found.")

        # 2. Serialize concurrent sends for this (match_id, user_id) until tx ends.
        lock_key = compute_chat_rate_limit_lock_key(match_id, user.id)
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_key})

        # 3. Sliding-window count strictly using PostgreSQL server time.
        db_now = db.execute(select(func.now())).scalar_one()
        window_start = db_now - timedelta(seconds=rate_limit_window_seconds)
        recent_timestamps = (
            db.execute(
                select(ChatMessage.created_at)
                .where(
                    ChatMessage.match_id == match_id,
                    ChatMessage.user_id == user.id,
                    ChatMessage.created_at > window_start,
                )
                .order_by(ChatMessage.created_at.asc())
            )
            .scalars()
            .all()
        )
        if len(recent_timestamps) >= rate_limit_max:
            # Earliest timestamp inside the current window determines when a slot opens.
            oldest = recent_timestamps[len(recent_timestamps) - rate_limit_max]
            elapsed = (db_now - oldest).total_seconds()
            remaining = max(1, math.ceil(rate_limit_window_seconds - elapsed))
            raise ChatRateLimitError(retry_after_seconds=remaining)

        # 4. Run moderation seam (M09 deferral placeholder; M10 enforces fail-closed AI).
        decision = moderation_hook(text_content)

        # 5. Persist plain-text chat message.
        msg = ChatMessage(
            match_id=match_id,
            user_id=user.id,
            text=text_content,
            moderation_status=decision.status,
            moderation_reason=decision.reason,
        )
        db.add(msg)
        db.flush()

        item = _to_chat_message_item(msg, user.name)

        # 6. Insert transactional outbox event (seq=NULL; never blocks ball ordering).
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

    # Reverse descending fetch so callers receive ascending chronological order.
    messages = [_to_chat_message_item(msg, display_name) for msg, display_name in reversed(rows)]
    return ChatHistoryResponse(matchId=match_id, messages=messages)
