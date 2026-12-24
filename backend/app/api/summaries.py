from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.ai.provider import LLMProvider
from app.core.config import Settings
from app.db.session import get_db
from app.schemas.summaries import (
    InningsSummaryListResponse,
    InningsSummaryResponse,
    SummaryGenerateRequest,
)
from app.services.match_service import MatchNotFoundError
from app.services.summaries import (
    SummaryInningsNotCompleteError,
    SummaryInningsNotFoundError,
    generate_or_get_innings_summary,
    get_persisted_innings_summary,
    list_match_summaries,
)

router = APIRouter(prefix="/api/matches", tags=["summaries"])


@router.get(
    "/{match_id}/summaries",
    response_model=InningsSummaryListResponse,
    status_code=status.HTTP_200_OK,
)
def get_match_summaries(
    match_id: str,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> InningsSummaryListResponse:
    """Public: list persisted innings summaries for a match (latest cycles, zero LLM calls)."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return list_match_summaries(db, match_id=match_id)
    except MatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc


@router.get(
    "/{match_id}/innings/{innings_no}/summary",
    response_model=InningsSummaryResponse,
    status_code=status.HTTP_200_OK,
)
def get_innings_summary(
    match_id: str,
    innings_no: Annotated[int, Path(ge=1, le=2)],
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    cycle: Annotated[int | None, Query(ge=1)] = None,
) -> InningsSummaryResponse:
    """Public: read a previously generated innings summary (zero LLM calls)."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return get_persisted_innings_summary(
            db, match_id=match_id, innings_no=innings_no, cycle_number=cycle
        )
    except (MatchNotFoundError, SummaryInningsNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except SummaryInningsNotCompleteError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post(
    "/{match_id}/innings/{innings_no}/summary",
    response_model=InningsSummaryResponse,
    status_code=status.HTTP_200_OK,
)
def create_or_get_innings_summary(
    match_id: str,
    innings_no: Annotated[int, Path(ge=1, le=2)],
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    payload: SummaryGenerateRequest | None = None,
) -> InningsSummaryResponse:
    """Public: idempotently generate & persist a grounded 3-highlight innings summary."""
    provider: LLMProvider = request.app.state.llm_provider
    cfg: Settings = request.app.state.settings
    cycle = payload.cycle if payload is not None else None
    try:
        return generate_or_get_innings_summary(
            db,
            match_id=match_id,
            innings_no=innings_no,
            provider=provider,
            cycle_number=cycle,
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )
    except (MatchNotFoundError, SummaryInningsNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except SummaryInningsNotCompleteError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
