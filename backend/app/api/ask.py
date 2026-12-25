from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.provider import LLMProvider
from app.core.config import Settings
from app.db.models import Match
from app.db.session import get_db
from app.schemas.ask import AskRequest, AskResponse
from app.services.ask import AskUnavailableError, answer_match_question
from app.services.match_service import MatchNotFoundError

router = APIRouter(prefix="/api/matches", tags=["ask"])

_MAX_CACHE_ENTRIES = 200
_state_lock = threading.Lock()
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)
_answer_cache: dict[tuple[str, int, str], tuple[float, AskResponse]] = {}


def reset_ask_guards() -> None:
    """Clear in-memory Ask rate-limit buckets and cache (used by tests)."""
    with _state_lock:
        _rate_buckets.clear()
        _answer_cache.clear()


def _normalize_question(question: str) -> str:
    return " ".join(question.lower().strip().split())


def _get_cached_answer(
    match_id: str,
    last_seq: int,
    norm_q: str,
    now: float,
) -> AskResponse | None:
    with _state_lock:
        entry = _answer_cache.get((match_id, last_seq, norm_q))
        if entry is None:
            return None
        expires_at, resp = entry
        if now >= expires_at:
            _answer_cache.pop((match_id, last_seq, norm_q), None)
            return None
        return resp


def _put_cached_answer(
    match_id: str,
    last_seq: int,
    norm_q: str,
    resp: AskResponse,
    ttl_seconds: int,
    now: float,
) -> None:
    if ttl_seconds <= 0:
        return
    with _state_lock:
        if len(_answer_cache) >= _MAX_CACHE_ENTRIES:
            expired = [k for k, (exp, _) in _answer_cache.items() if now >= exp]
            for k in expired:
                _answer_cache.pop(k, None)
            if len(_answer_cache) >= _MAX_CACHE_ENTRIES:
                oldest_key = next(iter(_answer_cache))
                _answer_cache.pop(oldest_key, None)
        _answer_cache[(match_id, last_seq, norm_q)] = (now + ttl_seconds, resp)


def _check_rate_limit(
    client_key: str,
    *,
    limit: int,
    window_seconds: int,
    now: float,
) -> int | None:
    """Return Retry-After seconds if rate-limited, else record hit and return None."""
    cutoff = now - window_seconds
    with _state_lock:
        bucket = _rate_buckets[client_key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, math.ceil(bucket[0] + window_seconds - now))
            return retry_after
        bucket.append(now)
        if len(_rate_buckets) > _MAX_CACHE_ENTRIES * 2:
            empty_keys = [k for k, q in _rate_buckets.items() if not q]
            for k in empty_keys:
                _rate_buckets.pop(k, None)
        return None


@router.post(
    "/{match_id}/ask",
    response_model=AskResponse,
    status_code=status.HTTP_200_OK,
)
def ask_the_match(
    match_id: str,
    payload: AskRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> AskResponse:
    """Public: answer a natural-language question grounded strictly in PostgreSQL match data."""
    provider: LLMProvider = request.app.state.llm_provider
    cfg: Settings = request.app.state.settings

    # Look up current match sequence cheaply so duplicate questions at the same ball hit cache
    # without invoking the LLM again.
    next_seq = db.execute(
        select(Match.next_seq).where(Match.id == match_id)
    ).scalar_one_or_none()
    if next_seq is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        )
    last_seq = max(int(next_seq) - 1, 0)
    norm_q = _normalize_question(payload.question)
    now = time.monotonic()

    cached = _get_cached_answer(match_id, last_seq, norm_q, now)
    if cached is not None:
        return cached

    client_host = request.client.host if request.client is not None else "unknown"
    retry_after = _check_rate_limit(
        client_host,
        limit=cfg.ask_rate_limit_max,
        window_seconds=cfg.ask_rate_limit_window_seconds,
        now=now,
    )
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many questions right now. Please try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )

    try:
        answer = answer_match_question(
            db,
            match_id=match_id,
            question=payload.question,
            provider=provider,
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )
    except MatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc
    except AskUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    # Cache verified/supported answers briefly keyed by (match_id, last_seq, question).
    if answer.verified:
        _put_cached_answer(
            match_id,
            last_seq,
            norm_q,
            answer,
            cfg.ask_cache_ttl_seconds,
            time.monotonic(),
        )
    return answer
