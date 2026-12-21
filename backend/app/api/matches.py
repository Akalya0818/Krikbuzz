from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, require_admin
from app.core.config import Settings
from app.db.models import User
from app.db.session import get_db
from app.schemas.matches import MatchDetailResponse, MatchesListResponse
from app.services.match_queries import (
    get_match_detail_snapshot,
    list_matches_snapshot,
    prepare_replay_context,
    stream_replay_json,
)
from app.services.match_service import MatchNotFoundError, advance_match_delivery

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/matches", tags=["matches"])

_PG_BIGINT_MAX = 9_223_372_036_854_775_807


@router.get("", response_model=MatchesListResponse, status_code=status.HTTP_200_OK)
def list_matches(db: Annotated[Session, Depends(get_db)]) -> MatchesListResponse:
    """Public: list matches with active scoreboard and consistent lastSeq."""
    return list_matches_snapshot(db)


@router.get("/{match_id}", response_model=MatchDetailResponse, status_code=status.HTTP_200_OK)
def get_match_detail(
    match_id: str,
    db: Annotated[Session, Depends(get_db)],
) -> MatchDetailResponse:
    """Public: full match detail, deterministic scorecards, and current over."""
    try:
        return get_match_detail_snapshot(db, match_id)
    except MatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc


@router.get("/{match_id}/balls", status_code=status.HTTP_200_OK)
def replay_match_balls(
    match_id: str,
    db: Annotated[Session, Depends(get_db)],
    since: Annotated[int, Query(ge=0, le=_PG_BIGINT_MAX)] = 0,
):
    """Public: return every ball with seq > since up to the captured high-water mark."""
    try:
        ctx = prepare_replay_context(db, match_id, since)
    except MatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc

    if ctx is None:
        return JSONResponse(content={"balls": []})

    return StreamingResponse(
        stream_replay_json(db, ctx),
        media_type="application/json",
    )


@router.post("/{match_id}/simulate", status_code=status.HTTP_200_OK)
def simulate_next_delivery(
    match_id: str,
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> dict[str, Any]:
    """Admin-only: advance the match by one deterministic delivery."""
    try:
        payload = advance_match_delivery(db, match_id, base_seed=settings.demo_seed)
        dispatcher = getattr(request.app.state, "outbox_dispatcher", None)
        if dispatcher is not None:
            dispatcher.notify()
        return payload
    except MatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc
    except Exception as exc:
        logger.error("Admin simulate failed (match_id=%s): %s", match_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to simulate next delivery.",
        ) from exc
