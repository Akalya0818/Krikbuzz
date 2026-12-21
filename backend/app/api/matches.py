from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, require_admin
from app.core.config import Settings
from app.db.models import User
from app.db.session import get_db
from app.services.match_service import MatchNotFoundError, advance_match_delivery

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/matches", tags=["matches"])


@router.post("/{match_id}/simulate", status_code=status.HTTP_200_OK)
def simulate_next_delivery(
    match_id: str,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> dict[str, Any]:
    """Admin-only: advance the match by one deterministic delivery."""
    try:
        return advance_match_delivery(db, match_id, base_seed=settings.demo_seed)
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
