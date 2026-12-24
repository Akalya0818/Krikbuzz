"""Opt-in Web Push notification service, worker, and provider abstraction (Module 24).

Security & Reliability guarantees:
- Subscription ownership is ALWAYS scoped to the authenticated user_id.
- Full endpoints, p256dh, auth, and VAPID private keys are NEVER logged or returned in lists.
- Notification delivery jobs are idempotent per (subscription_id, event_kind, match_id, seq).
- Failed deliveries retry with bounded exponential backoff until max_attempts -> dead_letter.
- Expired subscriptions (404 / 410 from push provider) are permanently removed.
- External push delivery is best-effort at-least-once (no false exactly-once claim).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.models import NotificationJob, NotificationPreference, PushSubscription
from app.schemas.push import (
    NotificationPreferencesModel,
    PushSubscriptionCreateRequest,
    PushSubscriptionItem,
)
from app.services.events import to_utc_iso

logger = logging.getLogger(__name__)

EventKind = Literal["wicket", "innings_complete", "match_complete"]
PushOutcome = Literal["sent", "retryable_failure", "expired"]
_SAFE_MATCH_ID = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


@dataclass(frozen=True, slots=True)
class PushDeliveryResult:
    outcome: PushOutcome
    error: str | None = None


class PushProvider(Protocol):
    def send(
        self,
        *,
        endpoint: str,
        p256dh: str,
        auth: str,
        payload: dict[str, Any],
        timeout_seconds: float,
    ) -> PushDeliveryResult: ...


class DisabledPushProvider:
    """Honest fallback when VAPID keys / PUSH_ENABLED are not configured."""

    def send(
        self,
        *,
        endpoint: str,  # noqa: ARG002
        p256dh: str,  # noqa: ARG002
        auth: str,  # noqa: ARG002
        payload: dict[str, Any],  # noqa: ARG002
        timeout_seconds: float,  # noqa: ARG002
    ) -> PushDeliveryResult:
        return PushDeliveryResult(outcome="retryable_failure", error="push_provider_disabled")


def mask_endpoint_host(endpoint: str) -> str:
    parsed = urlparse(endpoint)
    return parsed.hostname or "unknown"


def is_user_eligible_for_event(
    pref: NotificationPreference | None,
    *,
    match_id: str,
    event_kind: EventKind,
) -> bool:
    """Enforce global, category, and per-match mute preferences server-side."""
    if pref is None:
        return True
    if not pref.enabled:
        return False
    muted = pref.muted_matches if isinstance(pref.muted_matches, list) else []
    if match_id in muted:
        return False
    if event_kind == "wicket":
        return bool(pref.wickets)
    if event_kind == "innings_complete":
        return bool(pref.innings_complete)
    if event_kind == "match_complete":
        return bool(pref.match_complete)
    return False


def build_alert_payload(
    *,
    match_id: str,
    event_kind: EventKind,
    title: str,
    body: str,
) -> dict[str, str]:
    """Build minimal non-sensitive notification payload with validated match route."""
    safe_match = match_id if _SAFE_MATCH_ID.match(match_id) else "demo"
    return {
        "title": title[:80],
        "body": body[:160],
        "eventKind": event_kind,
        "matchId": safe_match,
        "path": f"/matches/{safe_match}",
    }


def upsert_subscription(
    db: Session,
    *,
    user_id: UUID,
    req: PushSubscriptionCreateRequest,
) -> PushSubscriptionItem:
    existing = db.execute(
        select(PushSubscription).where(PushSubscription.endpoint == req.endpoint)
    ).scalar_one_or_none()
    if existing is not None:
        if existing.user_id != user_id:
            raise PermissionError("Subscription endpoint belongs to another user.")
        existing.p256dh = req.keys.p256dh
        existing.auth = req.keys.auth
        existing.enabled = True
        db.commit()
        db.refresh(existing)
        sub = existing
    else:
        sub = PushSubscription(
            user_id=user_id,
            endpoint=req.endpoint,
            p256dh=req.keys.p256dh,
            auth=req.keys.auth,
            enabled=True,
        )
        db.add(sub)
        db.commit()
        db.refresh(sub)

    return PushSubscriptionItem(
        id=str(sub.id),
        endpointHost=mask_endpoint_host(sub.endpoint),
        enabled=sub.enabled,
        createdAt=to_utc_iso(sub.created_at),
    )


def list_user_subscriptions(db: Session, *, user_id: UUID) -> list[PushSubscriptionItem]:
    rows = (
        db.execute(
            select(PushSubscription)
            .where(PushSubscription.user_id == user_id)
            .order_by(PushSubscription.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [
        PushSubscriptionItem(
            id=str(r.id),
            endpointHost=mask_endpoint_host(r.endpoint),
            enabled=r.enabled,
            createdAt=to_utc_iso(r.created_at),
        )
        for r in rows
    ]


def delete_user_subscription(db: Session, *, user_id: UUID, subscription_id: UUID) -> bool:
    sub = db.execute(
        select(PushSubscription).where(
            PushSubscription.id == subscription_id,
            PushSubscription.user_id == user_id,
        )
    ).scalar_one_or_none()
    if sub is None:
        return False
    db.delete(sub)
    db.commit()
    return True


def get_preferences(db: Session, *, user_id: UUID) -> NotificationPreferencesModel:
    row = db.execute(
        select(NotificationPreference).where(NotificationPreference.user_id == user_id)
    ).scalar_one_or_none()
    if row is None:
        return NotificationPreferencesModel()
    return NotificationPreferencesModel(
        enabled=row.enabled,
        wickets=row.wickets,
        inningsComplete=row.innings_complete,
        matchComplete=row.match_complete,
        mutedMatches=list(row.muted_matches or []),
    )


def save_preferences(
    db: Session,
    *,
    user_id: UUID,
    model: NotificationPreferencesModel,
) -> NotificationPreferencesModel:
    row = db.execute(
        select(NotificationPreference).where(NotificationPreference.user_id == user_id)
    ).scalar_one_or_none()
    if row is None:
        row = NotificationPreference(
            user_id=user_id,
            enabled=model.enabled,
            wickets=model.wickets,
            innings_complete=model.inningsComplete,
            match_complete=model.matchComplete,
            muted_matches=model.mutedMatches,
        )
        db.add(row)
    else:
        row.enabled = model.enabled
        row.wickets = model.wickets
        row.innings_complete = model.inningsComplete
        row.match_complete = model.matchComplete
        row.muted_matches = model.mutedMatches
    db.commit()
    return model


def enqueue_match_alert_jobs(
    db: Session,
    *,
    match_id: str,
    event_kind: EventKind,
    event_seq: int,
    title: str,
    body: str,
    max_attempts: int = 3,
) -> int:
    """Idempotently enqueue one NotificationJob per eligible active subscription."""
    subs = (
        db.execute(select(PushSubscription).where(PushSubscription.enabled.is_(True)))
        .scalars()
        .all()
    )
    if not subs:
        return 0

    user_ids = list({s.user_id for s in subs})
    prefs = {
        p.user_id: p
        for p in db.execute(
            select(NotificationPreference).where(NotificationPreference.user_id.in_(user_ids))
        ).scalars()
    }
    payload = build_alert_payload(match_id=match_id, event_kind=event_kind, title=title, body=body)
    created = 0
    for sub in subs:
        if not is_user_eligible_for_event(
            prefs.get(sub.user_id), match_id=match_id, event_kind=event_kind
        ):
            continue
        idem_key = f"push:{sub.id}:{event_kind}:{match_id}:{event_seq}"
        res = db.execute(
            pg_insert(NotificationJob)
            .values(
                subscription_id=sub.id,
                match_id=match_id,
                event_kind=event_kind,
                idempotency_key=idem_key,
                payload=payload,
                status="pending",
                attempts=0,
                max_attempts=max_attempts,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
            .returning(NotificationJob.id)
        ).first()
        if res is not None:
            created += 1
    db.commit()
    return created


def process_pending_notification_jobs(
    db: Session,
    *,
    provider: PushProvider,
    timeout_seconds: float = 5.0,
    batch_size: int = 25,
) -> dict[str, int]:
    """Process due notification jobs with bounded backoff, dead-lettering, and expired cleanup."""
    now = datetime.now(UTC)
    jobs = (
        db.execute(
            select(NotificationJob)
            .where(
                NotificationJob.status.in_(("pending", "failed")),
                NotificationJob.next_run_at <= now,
            )
            .order_by(NotificationJob.created_at.asc())
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    stats = {"sent": 0, "retried": 0, "deadLetter": 0, "expiredRemoved": 0}
    for job in jobs:
        sub = db.execute(
            select(PushSubscription).where(PushSubscription.id == job.subscription_id)
        ).scalar_one_or_none()
        if sub is None or not sub.enabled:
            job.status = "dead_letter"
            job.last_error = "subscription_missing_or_disabled"
            stats["deadLetter"] += 1
            continue

        result = provider.send(
            endpoint=sub.endpoint,
            p256dh=sub.p256dh,
            auth=sub.auth,
            payload=job.payload,
            timeout_seconds=timeout_seconds,
        )
        job.attempts += 1
        if result.outcome == "sent":
            job.status = "sent"
            job.sent_at = now
            job.last_error = None
            stats["sent"] += 1
        elif result.outcome == "expired":
            db.delete(sub)
            stats["expiredRemoved"] += 1
        else:
            job.last_error = (result.error or "delivery_failed")[:200]
            if job.attempts >= job.max_attempts:
                job.status = "dead_letter"
                stats["deadLetter"] += 1
            else:
                delay_s = min(5 * (2 ** (job.attempts - 1)), 300)
                job.status = "failed"
                job.next_run_at = now + timedelta(seconds=delay_s)
                stats["retried"] += 1

    db.commit()
    return stats
