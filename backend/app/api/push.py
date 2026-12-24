from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import Settings
from app.db.models import User
from app.db.session import get_db
from app.schemas.push import (
    NotificationPreferencesModel,
    PushConfigResponse,
    PushSubscriptionCreateRequest,
    PushSubscriptionItem,
    PushSubscriptionListResponse,
)
from app.services.push import (
    delete_user_subscription,
    get_preferences,
    list_user_subscriptions,
    save_preferences,
    upsert_subscription,
)

router = APIRouter(prefix="/api/push", tags=["push"])


@router.get("/config", response_model=PushConfigResponse, status_code=status.HTTP_200_OK)
def get_push_config(request: Request) -> PushConfigResponse:
    """Public: expose only enabled flag and PUBLIC VAPID key (never private key)."""
    cfg: Settings = request.app.state.settings
    return PushConfigResponse(
        enabled=cfg.push_enabled,
        vapidPublicKey=cfg.vapid_public_key if cfg.push_enabled else None,
    )


@router.get(
    "/subscriptions",
    response_model=PushSubscriptionListResponse,
    status_code=status.HTTP_200_OK,
)
def list_subscriptions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PushSubscriptionListResponse:
    return PushSubscriptionListResponse(
        subscriptions=list_user_subscriptions(db, user_id=current_user.id)
    )


@router.post(
    "/subscriptions",
    response_model=PushSubscriptionItem,
    status_code=status.HTTP_201_CREATED,
)
def register_subscription(
    payload: PushSubscriptionCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PushSubscriptionItem:
    try:
        return upsert_subscription(db, user_id=current_user.id, req=payload)
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot modify a subscription owned by another user.",
        ) from exc


@router.delete("/subscriptions/{subscription_id}", status_code=status.HTTP_200_OK)
def remove_subscription(
    subscription_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, bool]:
    deleted = delete_user_subscription(db, user_id=current_user.id, subscription_id=subscription_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription not found.",
        )
    return {"deleted": True}


@router.get(
    "/preferences",
    response_model=NotificationPreferencesModel,
    status_code=status.HTTP_200_OK,
)
def read_preferences(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationPreferencesModel:
    return get_preferences(db, user_id=current_user.id)


@router.put(
    "/preferences",
    response_model=NotificationPreferencesModel,
    status_code=status.HTTP_200_OK,
)
def update_preferences(
    payload: NotificationPreferencesModel,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationPreferencesModel:
    return save_preferences(db, user_id=current_user.id, model=payload)
