from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.ai.provider import LLMProvider
from app.core.config import Settings
from app.db.session import get_db
from app.schemas.ask import AskRequest, AskResponse
from app.services.ask import AskUnavailableError, answer_match_question
from app.services.match_service import MatchNotFoundError

router = APIRouter(prefix="/api/matches", tags=["ask"])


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
    try:
        return answer_match_question(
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
