from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commentary import CommentaryListResponse
from app.services.commentary import CommentaryMatchNotFoundError, get_match_commentary

router = APIRouter(prefix="/api/matches", tags=["commentary"])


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
