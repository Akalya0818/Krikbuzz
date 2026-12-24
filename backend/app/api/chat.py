from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.chat import ChatCreateRequest, ChatHistoryResponse, ChatMessageItem
from app.services.chat import (
    ChatMatchNotFoundError,
    ChatModerationRejectedError,
    ChatModerationUnavailableError,
    ChatRateLimitError,
    fail_closed_moderation_seam,
    get_match_chat_history,
    post_chat_message,
)

router = APIRouter(prefix="/api/matches", tags=["chat"])


@router.post(
    "/{match_id}/chat",
    response_model=ChatMessageItem,
    status_code=status.HTTP_201_CREATED,
)
def create_chat_message(
    match_id: str,
    payload: ChatCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatMessageItem:
    """Post a moderated, rate-limited fan chat message (5 msg / 10s per user per match)."""
    moderator = getattr(request.app.state, "chat_moderator", None)
    hook = moderator.moderate if moderator is not None else fail_closed_moderation_seam
    try:
        item = post_chat_message(
            db,
            match_id=match_id,
            user=current_user,
            text_content=payload.text,
            moderation_hook=hook,
        )
    except ChatMatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc
    except ChatRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    except ChatModerationRejectedError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except ChatModerationUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    # Wake outbox dispatcher strictly after approved DB commit.
    dispatcher = getattr(request.app.state, "outbox_dispatcher", None)
    if dispatcher is not None:
        dispatcher.notify()
    return item


@router.get(
    "/{match_id}/chat",
    response_model=ChatHistoryResponse,
    status_code=status.HTTP_200_OK,
)
def list_chat_messages(
    match_id: str,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ChatHistoryResponse:
    """Public: fetch the latest `limit` chat messages in ascending chronological order."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return get_match_chat_history(db, match_id=match_id, limit=limit)
    except ChatMatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        ) from exc
