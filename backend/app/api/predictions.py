from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.predictions import (
    LeaderboardResponse,
    MyPredictionsResponse,
    PredictionCreateRequest,
    PredictionItem,
)
from app.services.predictions import (
    PredictionConflictError,
    PredictionMatchNotFoundError,
    PredictionValidationError,
    compute_leaderboard,
    get_user_predictions,
    submit_prediction,
)

router = APIRouter(prefix="/api/matches", tags=["predictions"])


@router.post(
    "/{match_id}/predictions",
    response_model=PredictionItem,
    status_code=status.HTTP_201_CREATED,
)
def create_prediction(
    match_id: str,
    payload: PredictionCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PredictionItem:
    """Submit a runs-bucket prediction for an upcoming over in the active innings."""
    try:
        return submit_prediction(db, match_id=match_id, user=current_user, payload=payload)
    except PredictionMatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc
    except PredictionValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except PredictionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get(
    "/{match_id}/leaderboard",
    response_model=LeaderboardResponse,
    status_code=status.HTTP_200_OK,
)
def get_leaderboard(
    match_id: str,
    db: Annotated[Session, Depends(get_db)],
) -> LeaderboardResponse:
    """Public live leaderboard derived solely from settled predictions."""
    try:
        return compute_leaderboard(db, match_id)
    except PredictionMatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc


@router.get(
    "/{match_id}/predictions/me",
    response_model=MyPredictionsResponse,
    status_code=status.HTTP_200_OK,
)
def get_my_predictions(
    match_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MyPredictionsResponse:
    """Return ONLY the authenticated user's predictions for this match."""
    try:
        return get_user_predictions(db, match_id=match_id, user_id=current_user.id)
    except PredictionMatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc
