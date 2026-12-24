from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    Delivery,
    Innings,
    Match,
    MatchCycle,
    OverSummary,
    Prediction,
    PredictionSettlement,
    User,
    WSOutbox,
)
from app.schemas.predictions import (
    BucketType,
    LeaderboardEntry,
    LeaderboardResponse,
    MyPredictionsResponse,
    PredictionCreateRequest,
    PredictionItem,
)
from app.services.events import to_utc_iso

logger = logging.getLogger(__name__)

_BUCKET_ORDER: dict[str, int] = {"0-5": 0, "6-10": 1, "11+": 2}


class PredictionMatchNotFoundError(LookupError):
    """Raised when the requested match does not exist."""


class PredictionConflictError(RuntimeError):
    """Raised for stale cycle, wrong innings, started over, or duplicate prediction (HTTP 409)."""


class PredictionValidationError(ValueError):
    """Raised when over exceeds configured overs_per_innings (HTTP 422)."""


def runs_to_bucket(runs: int) -> BucketType:
    if runs < 0:
        raise ValueError("runs must be non-negative")
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def score_prediction(predicted_bucket: str, actual_runs: int) -> tuple[BucketType, int, bool]:
    """Return (actual_bucket, points, is_exact): exact=10, adjacent=3, non-adjacent=0."""
    actual_bucket = runs_to_bucket(actual_runs)
    dist = abs(_BUCKET_ORDER[predicted_bucket] - _BUCKET_ORDER[actual_bucket])
    if dist == 0:
        return actual_bucket, 10, True
    if dist == 1:
        return actual_bucket, 3, False
    return actual_bucket, 0, False


def submit_prediction(
    db: Session,
    *,
    match_id: str,
    user: User,
    payload: PredictionCreateRequest,
) -> PredictionItem:
    """Submit a prediction under global lock order: match -> active cycle -> active innings."""
    try:
        # 1. Global lock order matches advance_match_delivery (deadlock-free).
        match = db.execute(
            select(Match).where(Match.id == match_id).with_for_update()
        ).scalar_one_or_none()
        if match is None:
            raise PredictionMatchNotFoundError(f"Match '{match_id}' not found.")

        if payload.over > match.overs_per_innings:
            raise PredictionValidationError(
                f"Over must be between 1 and {match.overs_per_innings}."
            )

        # 2. Active cycle lock
        active_cycle = db.execute(
            select(MatchCycle)
            .where(MatchCycle.match_id == match.id, MatchCycle.status == "active")
            .with_for_update()
        ).scalar_one_or_none()
        if active_cycle is None:
            raise PredictionConflictError("No active match cycle available for predictions.")

        if payload.cycle is not None and payload.cycle != active_cycle.cycle_number:
            raise PredictionConflictError(
                f"Requested cycle {payload.cycle} is not active "
                f"(active cycle is {active_cycle.cycle_number})."
            )

        # 3. Active innings lock
        active_innings = db.execute(
            select(Innings)
            .where(Innings.cycle_id == active_cycle.id, Innings.status == "in_progress")
            .with_for_update()
        ).scalar_one_or_none()
        if active_innings is None:
            raise PredictionConflictError("No active innings available for predictions.")

        if payload.innings != active_innings.innings_no:
            raise PredictionConflictError(
                f"Predictions are open only for active innings {active_innings.innings_no}."
            )

        # Lock check: ANY persisted delivery (including wide or no-ball) locks the over!
        if payload.over <= (active_innings.legal_deliveries // 6):
            raise PredictionConflictError("This over has already completed.")

        existing_delivery = db.execute(
            select(Delivery.id)
            .where(Delivery.innings_id == active_innings.id, Delivery.over_no == payload.over)
            .limit(1)
        ).scalar_one_or_none()
        if existing_delivery is not None:
            raise PredictionConflictError("This over has already started and is locked.")

        existing_summary = db.execute(
            select(OverSummary.id)
            .where(
                OverSummary.innings_id == active_innings.id,
                OverSummary.over_no == payload.over,
            )
            .limit(1)
        ).scalar_one_or_none()
        if existing_summary is not None:
            raise PredictionConflictError("This over has already started and is locked.")

        prediction = Prediction(
            user_id=user.id,
            innings_id=active_innings.id,
            over_no=payload.over,
            bucket=payload.bucket,
            status="pending",
        )
        db.add(prediction)
        try:
            db.commit()
            db.refresh(prediction)
        except IntegrityError as exc:
            db.rollback()
            raise PredictionConflictError(
                "You have already submitted a prediction for this innings and over."
            ) from exc

        return PredictionItem(
            id=str(prediction.id),
            matchId=match.id,
            cycle=active_cycle.cycle_number,
            innings=active_innings.innings_no,
            over=prediction.over_no,
            bucket=prediction.bucket,  # type: ignore[arg-type]
            status=prediction.status,  # type: ignore[arg-type]
            createdAt=to_utc_iso(prediction.created_at),
        )
    except (PredictionMatchNotFoundError, PredictionConflictError, PredictionValidationError):
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def compute_leaderboard(db: Session, match_id: str) -> LeaderboardResponse:
    """Compute public leaderboard from settled predictions only (sequential deterministic rank)."""
    match_exists = db.execute(select(Match.id).where(Match.id == match_id)).scalar_one_or_none()
    if match_exists is None:
        raise PredictionMatchNotFoundError(f"Match '{match_id}' not found.")

    rows = db.execute(
        select(
            User.id,
            User.name,
            MatchCycle.cycle_number,
            PredictionSettlement.points,
            PredictionSettlement.is_exact,
            PredictionSettlement.created_at,
        )
        .join(Prediction, Prediction.user_id == User.id)
        .join(PredictionSettlement, PredictionSettlement.prediction_id == Prediction.id)
        .join(Innings, Innings.id == Prediction.innings_id)
        .join(MatchCycle, MatchCycle.id == Innings.cycle_id)
        .where(
            MatchCycle.match_id == match_id,
            Prediction.status == "settled",
        )
    ).all()

    agg: dict[UUID, dict[str, Any]] = {}
    for uid, name, cycle_no, points, is_exact, settled_at in rows:
        rec = agg.get(uid)
        if rec is None:
            rec = {
                "user_id": uid,
                "name": name,
                "total_points": 0,
                "exact_hits": 0,
                "adjacent_hits": 0,
                "settled_count": 0,
                "cycle_points": {},
                "last_settled_at": settled_at,
            }
            agg[uid] = rec
        rec["total_points"] += int(points)
        if is_exact:
            rec["exact_hits"] += 1
        elif int(points) == 3:
            rec["adjacent_hits"] += 1
        rec["settled_count"] += 1
        ck = str(cycle_no)
        rec["cycle_points"][ck] = rec["cycle_points"].get(ck, 0) + int(points)
        if settled_at is not None and (
            rec["last_settled_at"] is None or settled_at > rec["last_settled_at"]
        ):
            rec["last_settled_at"] = settled_at

    # Deterministic tie-break: total_points DESC, exact_hits DESC, last_settled_at ASC, user_id ASC
    ordered = sorted(
        agg.values(),
        key=lambda r: (
            -r["total_points"],
            -r["exact_hits"],
            r["last_settled_at"] or datetime.max.replace(tzinfo=UTC),
            str(r["user_id"]),
        ),
    )

    entries = [
        LeaderboardEntry(
            rank=idx,
            userId=str(rec["user_id"]),
            name=rec["name"],
            totalPoints=rec["total_points"],
            exactHits=rec["exact_hits"],
            adjacentHits=rec["adjacent_hits"],
            settledCount=rec["settled_count"],
            cyclePoints=rec["cycle_points"],
            lastSettledAt=to_utc_iso(rec["last_settled_at"]) if rec["last_settled_at"] else None,
        )
        for idx, rec in enumerate(ordered, start=1)
    ]
    return LeaderboardResponse(matchId=match_id, entries=entries)


def get_user_predictions(
    db: Session,
    *,
    match_id: str,
    user_id: UUID,
) -> MyPredictionsResponse:
    match_exists = db.execute(select(Match.id).where(Match.id == match_id)).scalar_one_or_none()
    if match_exists is None:
        raise PredictionMatchNotFoundError(f"Match '{match_id}' not found.")

    rows = db.execute(
        select(
            Prediction,
            MatchCycle.cycle_number,
            Innings.innings_no,
            PredictionSettlement.actual_runs,
            PredictionSettlement.actual_bucket,
            PredictionSettlement.points,
            PredictionSettlement.created_at,
        )
        .join(Innings, Innings.id == Prediction.innings_id)
        .join(MatchCycle, MatchCycle.id == Innings.cycle_id)
        .outerjoin(PredictionSettlement, PredictionSettlement.prediction_id == Prediction.id)
        .where(MatchCycle.match_id == match_id, Prediction.user_id == user_id)
        .order_by(
            MatchCycle.cycle_number.desc(),
            Innings.innings_no.desc(),
            Prediction.over_no.desc(),
        )
    ).all()

    items = [
        PredictionItem(
            id=str(pred.id),
            matchId=match_id,
            cycle=int(cycle_no),
            innings=int(inn_no),
            over=int(pred.over_no),
            bucket=pred.bucket,  # type: ignore[arg-type]
            status=pred.status,  # type: ignore[arg-type]
            actualRuns=actual_runs,
            actualBucket=actual_bucket,  # type: ignore[arg-type]
            points=points,
            createdAt=to_utc_iso(pred.created_at),
            settledAt=to_utc_iso(settled_at) if settled_at else None,
        )
        for pred, cycle_no, inn_no, actual_runs, actual_bucket, points, settled_at in rows
    ]
    return MyPredictionsResponse(predictions=items)


def settle_completed_over_in_tx(
    db: Session,
    *,
    match_id: str,
    cycle_number: int,
    innings: Innings,
    over_summary: OverSummary,
    triggering_seq: int,
    now_utc: datetime,
) -> int:
    """Idempotently settle all pending predictions for a completed over inside the caller's tx."""
    if not over_summary.is_complete or over_summary.legal_balls != 6:
        return 0

    pending = (
        db.execute(
            select(Prediction)
            .where(
                Prediction.innings_id == innings.id,
                Prediction.over_no == over_summary.over_no,
                Prediction.status == "pending",
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )

    actual_bucket = runs_to_bucket(over_summary.runs_total)
    newly_settled = 0

    for pred in pending:
        bucket_val, points, is_exact = score_prediction(pred.bucket, over_summary.runs_total)
        stmt = (
            pg_insert(PredictionSettlement)
            .values(
                prediction_id=pred.id,
                actual_runs=over_summary.runs_total,
                actual_bucket=bucket_val,
                points=points,
                is_exact=is_exact,
            )
            .on_conflict_do_nothing(index_elements=["prediction_id"])
            .returning(PredictionSettlement.id)
        )
        inserted_id = db.execute(stmt).scalar_one_or_none()
        pred.status = "settled"
        if inserted_id is not None:
            newly_settled += 1

    over_summary.settled_at = now_utc
    db.flush()

    if newly_settled > 0:
        settled_payload = {
            "type": "prediction_settled",
            "v": 1,
            "matchId": match_id,
            "cycle": cycle_number,
            "innings": innings.innings_no,
            "over": over_summary.over_no,
            "actualRuns": over_summary.runs_total,
            "actualBucket": actual_bucket,
            "settledCount": newly_settled,
            "seq": triggering_seq,
            "createdAt": to_utc_iso(now_utc),
        }
        db.execute(
            pg_insert(WSOutbox)
            .values(
                match_id=match_id,
                idempotency_key=f"prediction_settled:{innings.id}:{over_summary.over_no}",
                seq=triggering_seq,
                event_type="prediction_settled",
                payload=settled_payload,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )

        # Single public leaderboard snapshot after batch settlement (no per-user spam).
        lb = compute_leaderboard(db, match_id)
        lb_payload = {
            "type": "leaderboard",
            "v": 1,
            "matchId": match_id,
            "cycle": cycle_number,
            "innings": innings.innings_no,
            "over": over_summary.over_no,
            "seq": triggering_seq,
            "entries": [e.model_dump() for e in lb.entries],
            "createdAt": to_utc_iso(now_utc),
        }
        db.execute(
            pg_insert(WSOutbox)
            .values(
                match_id=match_id,
                idempotency_key=f"leaderboard:{innings.id}:{over_summary.over_no}",
                seq=triggering_seq,
                event_type="leaderboard",
                payload=lb_payload,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )

    return newly_settled


def void_remaining_predictions_in_tx(db: Session, *, innings_id: UUID) -> int:
    """Void all still-pending predictions (partial or undelivered future overs). Zero points."""
    pending = (
        db.execute(
            select(Prediction)
            .where(Prediction.innings_id == innings_id, Prediction.status == "pending")
            .with_for_update()
        )
        .scalars()
        .all()
    )
    for pred in pending:
        pred.status = "void"
    db.flush()
    return len(pending)
