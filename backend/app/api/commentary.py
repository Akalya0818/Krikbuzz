from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.ai.provider import LLMProvider
from app.core.config import Settings
from app.db.session import get_db
from app.schemas.commentary import CommentaryEnhanceResponse, CommentaryListResponse
from app.services.commentary import (
    CommentaryMatchNotFoundError,
    CommentaryUnavailableError,
    enhance_recent_commentary,
    get_match_commentary,
)

router = APIRouter(prefix="/api/matches", tags=["commentary"])

_ENHANCE_LIMIT = 6
_ENHANCE_WINDOW_S = 60
_rl_lock = threading.Lock()
_rl_buckets: dict[str, deque[float]] = defaultdict(deque)


def reset_commentary_rate_limit() -> None:
    with _rl_lock:
        _rl_buckets.clear()


def _check_enhance_rate_limit(client_key: str, now: float) -> int | None:
    cutoff = now - _ENHANCE_WINDOW_S
    with _rl_lock:
        bucket = _rl_buckets[client_key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= _ENHANCE_LIMIT:
            return max(1, math.ceil(bucket[0] + _ENHANCE_WINDOW_S - now))
        bucket.append(now)
        return None


@router.get(
    "/{match_id}/commentary",
    response_model=CommentaryListResponse,
    status_code=status.HTTP_200_OK,
)
def list_match_commentary(
    match_id: str,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> CommentaryListResponse:
    """Public: latest `limit` ball commentary rows in ascending seq order (template vs ai)."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return get_match_commentary(db, match_id=match_id, limit=limit)
    except CommentaryMatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc


@router.post(
    "/{match_id}/commentary/enhance",
    response_model=CommentaryEnhanceResponse,
    status_code=status.HTTP_200_OK,
)
def enhance_match_commentary(
    match_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> CommentaryEnhanceResponse:
    """On-demand AI commentary upgrade for up to 3 recent template balls (rate-limited)."""
    client_host = request.client.host if request.client is not None else "unknown"
    retry_after = _check_enhance_rate_limit(client_host, time.monotonic())
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Please wait a moment before generating more AI commentary.",
            headers={"Retry-After": str(retry_after)},
        )

    provider: LLMProvider = request.app.state.llm_provider
    cfg: Settings = request.app.state.settings
    try:
        upgraded, rejected, latest = enhance_recent_commentary(
            db,
            match_id=match_id,
            provider=provider,
            max_balls=3,
            timeout_seconds=max(cfg.llm_timeout_seconds, 8.0),
            max_retries=0,
        )
    except CommentaryMatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc
    except CommentaryUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    if upgraded > 0:
        dispatcher = getattr(request.app.state, "outbox_dispatcher", None)
        if dispatcher is not None:
            dispatcher.notify()

    return CommentaryEnhanceResponse(
        matchId=match_id,
        upgraded=upgraded,
        rejected=rejected,
        commentary=latest.commentary,
    )
