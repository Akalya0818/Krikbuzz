from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.ai.commentary import (
    COMMENTARY_SYSTEM_PROMPT,
    BallContextPacket,
    CommentaryBatchOutput,
    build_ball_context_from_payload,
    serialize_batch_prompt,
    validate_commentary_grounding,
)
from app.ai.provider import LLMError, LLMProvider
from app.cricket.rules import format_overs
from app.db.models import (
    AICommentary,
    AIJob,
    Delivery,
    Innings,
    Match,
    MatchCycle,
    Player,
    Team,
    WSOutbox,
)
from app.schemas.commentary import CommentaryEntry, CommentaryListResponse
from app.services.events import to_utc_iso

logger = logging.getLogger(__name__)


class CommentaryMatchNotFoundError(LookupError):
    """Raised when the requested match does not exist."""


class CommentaryUnavailableError(RuntimeError):
    """Raised when manual AI commentary enhancement fails or times out."""


def enhance_recent_commentary(
    db: Session,
    *,
    match_id: str,
    provider: LLMProvider,
    max_balls: int = 3,
    timeout_seconds: float | None = None,
    max_retries: int | None = 0,
) -> tuple[int, int, CommentaryListResponse]:
    """Manually upgrade up to `max_balls` recent template lines using grounded LLM output.

    Zero continuous background usage; holds no DB locks during the external LLM call;
    never downgrades existing `ai` rows back to `template`.
    """
    match = db.execute(select(Match.id).where(Match.id == match_id)).scalar_one_or_none()
    if match is None:
        raise CommentaryMatchNotFoundError(f"Match '{match_id}' not found.")

    safe_limit = max(1, min(6, max_balls))
    candidate_seqs = (
        db.execute(
            select(AICommentary.seq)
            .where(AICommentary.match_id == match_id, AICommentary.source == "template")
            .order_by(AICommentary.seq.desc())
            .limit(safe_limit)
        )
        .scalars()
        .all()
    )
    seqs = sorted(int(s) for s in candidate_seqs)
    if not seqs:
        return 0, 0, get_match_commentary(db, match_id=match_id, limit=50)

    packets, squad_names = _fetch_ball_contexts(db, match_id, seqs)
    # Release DB read transaction BEFORE the external LLM call.
    db.commit()
    if not packets:
        return 0, 0, get_match_commentary(db, match_id=match_id, limit=50)

    try:
        result = provider.generate_structured(
            system_prompt=COMMENTARY_SYSTEM_PROMPT,
            user_prompt=serialize_batch_prompt(packets),
            schema=CommentaryBatchOutput,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
    except LLMError as exc:
        logger.warning(
            "Manual AI commentary enhancement failed (match_id=%s, provider=%s, err=%s)",
            match_id,
            provider.name,
            exc.__class__.__name__,
        )
        raise CommentaryUnavailableError(
            "AI commentary enhancement is temporarily unavailable. Instant commentary stays active."
        ) from exc

    by_seq = {line.seq: line.text.strip() for line in result.parsed.lines}
    upgraded = 0
    rejected = 0
    now_utc = datetime.now(UTC)

    for ctx in packets:
        ai_text = by_seq.get(ctx.seq)
        if not ai_text:
            rejected += 1
            continue
        ok, reason = validate_commentary_grounding(ai_text, ctx, squad_names=squad_names)
        if not ok:
            rejected += 1
            logger.warning(
                "Rejected ungrounded manual AI commentary (match_id=%s, seq=%d, reason=%s)",
                match_id,
                ctx.seq,
                reason,
            )
            continue

        row = db.execute(
            select(AICommentary)
            .where(AICommentary.match_id == match_id, AICommentary.seq == ctx.seq)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None or row.source == "ai":
            continue

        row.text = ai_text
        row.source = "ai"
        row.model = result.model[:80]
        row.updated_at = now_utc

        outbox_payload = {
            "type": "commentary",
            "v": 1,
            "matchId": match_id,
            "seq": ctx.seq,
            "source": "ai",
            "model": result.model[:80],
            "text": ai_text,
            "createdAt": to_utc_iso(now_utc),
        }
        db.execute(
            pg_insert(WSOutbox)
            .values(
                match_id=match_id,
                idempotency_key=f"commentary:{match_id}:{ctx.seq}",
                seq=ctx.seq,
                event_type="commentary",
                payload=outbox_payload,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )
        upgraded += 1

    db.commit()
    logger.info(
        "Manual AI commentary enhanced (match_id=%s, upgraded=%d, rejected=%d, "
        "provider=%s, model=%s, latency_ms=%.2f, total_tokens=%s)",
        match_id,
        upgraded,
        rejected,
        result.provider,
        result.model,
        result.usage.latency_ms,
        result.usage.total_tokens,
    )
    return upgraded, rejected, get_match_commentary(db, match_id=match_id, limit=50)


def _fetch_ball_contexts(
    db: Session,
    match_id: str,
    seqs: list[int],
) -> tuple[list[BallContextPacket], set[str]]:
    if not seqs:
        return [], set()

    rows = db.execute(
        select(Delivery, MatchCycle.cycle_number, Innings)
        .join(MatchCycle, MatchCycle.id == Delivery.cycle_id)
        .join(Innings, Innings.id == Delivery.innings_id)
        .where(Delivery.match_id == match_id, Delivery.seq.in_(seqs))
        .order_by(Delivery.seq.asc())
    ).all()

    match = db.execute(select(Match).where(Match.id == match_id)).scalar_one()
    team_ids = [match.team_a_id, match.team_b_id]
    teams = db.execute(select(Team).where(Team.id.in_(team_ids))).scalars().all()
    team_names = {t.id: t.name for t in teams}
    players = db.execute(select(Player).where(Player.team_id.in_(team_ids))).scalars().all()
    player_names = {p.id: p.name for p in players}
    squad_names = {p.name for p in players}

    packets: list[BallContextPacket] = []
    for d, cycle_no, inn in rows:
        packets.append(
            build_ball_context_from_payload(
                seq=d.seq,
                match_id=d.match_id,
                cycle=cycle_no,
                innings=inn.innings_no,
                over=d.over_no,
                ball_in_over=d.ball_in_over,
                is_legal=d.is_legal,
                extra_type=d.extra_type,
                runs_batter=d.runs_batter,
                runs_extras=d.runs_extras,
                total_runs=d.total_runs,
                is_wicket=d.is_wicket,
                dismissal_type=d.dismissal_type,
                batter=player_names[d.batter_id],
                non_striker=player_names[d.non_striker_id],
                bowler=player_names[d.bowler_id],
                dismissed_player=(
                    player_names.get(d.dismissed_player_id) if d.dismissed_player_id else None
                ),
                batting_team=team_names[inn.batting_team_id],
                bowling_team=team_names[inn.bowling_team_id],
                post_runs=d.post_runs,
                post_wickets=d.post_wickets,
                overs_display=format_overs(d.post_legal_balls),
                target_runs=inn.target_runs,
            )
        )
    return packets, squad_names


def enqueue_commentary_batches(
    db: Session,
    *,
    match_id: str,
    batch_size: int = 6,
    flush_interval_seconds: float = 15.0,
    force_flush: bool = False,
) -> int:
    """Create durable, idempotent commentary_batch ai_jobs for unbatched template deliveries."""
    existing_jobs = (
        db.execute(
            select(AIJob.payload).where(
                AIJob.match_id == match_id,
                AIJob.kind == "commentary_batch",
            )
        )
        .scalars()
        .all()
    )
    covered_seqs: set[int] = set()
    for payload in existing_jobs:
        if isinstance(payload, dict):
            for s in payload.get("seqs", []):
                if isinstance(s, int):
                    covered_seqs.add(s)

    db_now = db.execute(select(func.now())).scalar_one()
    candidates = db.execute(
        select(AICommentary.seq, AICommentary.created_at)
        .where(
            AICommentary.match_id == match_id,
            AICommentary.source == "template",
        )
        .order_by(AICommentary.seq.asc())
        .limit(120)
    ).all()

    unbatched = [(seq, ts) for seq, ts in candidates if seq not in covered_seqs]
    if not unbatched:
        return 0

    created = 0
    idx = 0
    while idx < len(unbatched):
        chunk = unbatched[idx : idx + batch_size]
        oldest_ts = chunk[0][1]
        age_seconds = (db_now - oldest_ts).total_seconds()
        if not force_flush and len(chunk) < batch_size and age_seconds < flush_interval_seconds:
            break
        seqs = [s for s, _ in chunk]
        idem_key = f"commentary_batch:{match_id}:{seqs[0]}-{seqs[-1]}"
        res = db.execute(
            pg_insert(AIJob)
            .values(
                match_id=match_id,
                kind="commentary_batch",
                idempotency_key=idem_key,
                payload={"seqs": seqs},
                status="pending",
                attempts=0,
                max_attempts=3,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
            .returning(AIJob.id)
        ).scalar_one_or_none()
        if res is not None:
            created += 1
        idx += batch_size

    if created:
        db.commit()
    return created


def _claim_next_job(session_factory: sessionmaker[Session]) -> dict[str, Any] | None:
    """Short tx claiming one pending/failed commentary_batch job (SKIP LOCKED)."""
    with session_factory() as db:
        db_now = db.execute(select(func.now())).scalar_one()
        job = db.execute(
            select(AIJob)
            .where(
                AIJob.kind == "commentary_batch",
                AIJob.status.in_(("pending", "failed")),
                AIJob.next_run_at <= db_now,
                AIJob.attempts < AIJob.max_attempts,
            )
            .order_by(AIJob.next_run_at.asc(), AIJob.created_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()
        if job is None:
            return None
        job.status = "processing"
        job.attempts += 1
        claimed = {
            "id": job.id,
            "match_id": job.match_id,
            "seqs": [int(s) for s in (job.payload.get("seqs") or [])],
            "attempts": job.attempts,
            "max_attempts": job.max_attempts,
        }
        db.commit()
        return claimed


def process_one_commentary_job(
    session_factory: sessionmaker[Session],
    provider: LLMProvider,
) -> dict[str, int | str] | None:
    """Process one claimed commentary_batch job with zero DB locks held during the LLM call."""
    claimed = _claim_next_job(session_factory)
    if claimed is None:
        return None

    job_id: UUID = claimed["id"]
    match_id: str = claimed["match_id"]
    seqs: list[int] = claimed["seqs"]
    attempts: int = claimed["attempts"]
    max_attempts: int = claimed["max_attempts"]

    # Load verified context outside the claim lock.
    with session_factory() as db:
        packets, squad_names = _fetch_ball_contexts(db, match_id, seqs)
    if not packets:
        with session_factory() as db:
            job = db.execute(select(AIJob).where(AIJob.id == job_id)).scalar_one_or_none()
            if job is not None:
                job.status = "completed"
                job.last_error = "no_deliveries_found"
                db.commit()
        return {"jobId": str(job_id), "status": "completed", "upgraded": 0, "rejected": 0}

    # External LLM call (NO DB transaction or lock held).
    try:
        result = provider.generate_structured(
            system_prompt=COMMENTARY_SYSTEM_PROMPT,
            user_prompt=serialize_batch_prompt(packets),
            schema=CommentaryBatchOutput,
        )
    except LLMError as exc:
        err_msg = f"{exc.__class__.__name__}: {str(exc)[:200]}"
        with session_factory() as db:
            job = db.execute(select(AIJob).where(AIJob.id == job_id)).scalar_one_or_none()
            if job is not None:
                if attempts >= max_attempts:
                    job.status = "dead_letter"
                else:
                    job.status = "failed"
                    backoff = min(2.0 * (2 ** (attempts - 1)), 30.0)
                    job.next_run_at = datetime.now(UTC) + timedelta(seconds=backoff)
                job.last_error = err_msg
                db.commit()
        logger.warning(
            "Commentary batch job failed (job_id=%s, attempts=%d/%d, error=%s)",
            job_id,
            attempts,
            max_attempts,
            err_msg,
        )
        return {
            "jobId": str(job_id),
            "status": "dead_letter" if attempts >= max_attempts else "failed",
            "upgraded": 0,
            "rejected": 0,
        }

    by_seq = {line.seq: line.text.strip() for line in result.parsed.lines}
    upgraded = 0
    rejected = 0
    now_utc = datetime.now(UTC)

    with session_factory() as db:
        for ctx in packets:
            ai_text = by_seq.get(ctx.seq)
            if not ai_text:
                rejected += 1
                continue
            ok, reason = validate_commentary_grounding(ai_text, ctx, squad_names=squad_names)
            if not ok:
                rejected += 1
                logger.warning(
                    "Rejected hallucinated AI commentary (match_id=%s, seq=%d, reason=%s)",
                    match_id,
                    ctx.seq,
                    reason,
                )
                continue

            row = db.execute(
                select(AICommentary)
                .where(AICommentary.match_id == match_id, AICommentary.seq == ctx.seq)
                .with_for_update()
            ).scalar_one_or_none()
            if row is None or row.source == "ai":
                continue  # Idempotent: never overwrite already-verified AI commentary.

            row.text = ai_text
            row.source = "ai"
            row.model = result.model[:80]
            row.updated_at = now_utc

            outbox_payload = {
                "type": "commentary",
                "v": 1,
                "matchId": match_id,
                "seq": ctx.seq,
                "source": "ai",
                "model": result.model[:80],
                "text": ai_text,
                "createdAt": to_utc_iso(now_utc),
            }
            db.execute(
                pg_insert(WSOutbox)
                .values(
                    match_id=match_id,
                    idempotency_key=f"commentary:{match_id}:{ctx.seq}",
                    seq=ctx.seq,
                    event_type="commentary",
                    payload=outbox_payload,
                )
                .on_conflict_do_nothing(index_elements=["idempotency_key"])
            )
            upgraded += 1

        job = db.execute(select(AIJob).where(AIJob.id == job_id)).scalar_one_or_none()
        if job is not None:
            job.status = "completed"
            job.last_error = None
        db.commit()

    logger.info(
        "Commentary batch completed (job_id=%s, match_id=%s, upgraded=%d, fallback=%d, "
        "provider=%s, model=%s, latency_ms=%.2f, total_tokens=%s)",
        job_id,
        match_id,
        upgraded,
        rejected,
        result.provider,
        result.model,
        result.usage.latency_ms,
        result.usage.total_tokens,
    )
    return {"jobId": str(job_id), "status": "completed", "upgraded": upgraded, "rejected": rejected}


def get_match_commentary(
    db: Session,
    *,
    match_id: str,
    limit: int = 50,
) -> CommentaryListResponse:
    """Public: latest `limit` commentary rows in ascending seq order (honest template vs ai)."""
    match_exists = db.execute(select(Match.id).where(Match.id == match_id)).scalar_one_or_none()
    if match_exists is None:
        raise CommentaryMatchNotFoundError(f"Match '{match_id}' not found.")

    rows = (
        db.execute(
            select(AICommentary)
            .where(AICommentary.match_id == match_id)
            .order_by(AICommentary.seq.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    entries = [
        CommentaryEntry(
            seq=r.seq,
            text=r.text,
            source=r.source,
            model=r.model,
            createdAt=to_utc_iso(r.created_at),
            updatedAt=to_utc_iso(r.updated_at),
        )
        for r in reversed(rows)
    ]
    return CommentaryListResponse(matchId=match_id, commentary=entries)


class CommentaryWorker:
    """Single-leader async background worker for non-blocking AI commentary micro-batches."""

    def __init__(
        self,
        *,
        engine: Engine,
        session_factory: sessionmaker[Session],
        provider: LLMProvider,
        match_id: str = "demo",
        batch_size: int = 6,
        flush_interval_seconds: float = 15.0,
        poll_interval_seconds: float = 2.0,
        leader_retry_seconds: float = 5.0,
        advisory_lock_key: int = 202612210011,
        on_commit: Any = None,
    ) -> None:
        self._engine = engine
        self._session_factory = session_factory
        self._provider = provider
        self._match_id = match_id
        self._batch_size = batch_size
        self._flush_interval = flush_interval_seconds
        self._poll_interval = poll_interval_seconds
        self._leader_retry = leader_retry_seconds
        self._lock_key = advisory_lock_key
        self._on_commit = on_commit
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._lock_conn: Connection | None = None
        self.is_leader = False

    def try_acquire_leadership(self) -> bool:
        if self._lock_conn is not None:
            return self.is_leader
        conn = self._engine.connect().execution_options(isolation_level="AUTOCOMMIT")
        try:
            acquired = bool(
                conn.execute(
                    text("SELECT pg_try_advisory_lock(:k)"), {"k": self._lock_key}
                ).scalar_one()
            )
            if acquired:
                self._lock_conn = conn
                self.is_leader = True
                logger.info("Commentary worker acquired leadership (lock_key=%d)", self._lock_key)
                return True
            conn.close()
            return False
        except Exception:
            conn.close()
            raise

    def release_leadership(self) -> None:
        conn = self._lock_conn
        self._lock_conn = None
        self.is_leader = False
        if conn is None:
            return
        try:
            conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": self._lock_key})
        except Exception as exc:
            logger.warning("Failed to release commentary advisory lock: %s", exc)
        finally:
            conn.close()

    def _run_cycle_sync(self) -> int:
        with self._session_factory() as db:
            enqueue_commentary_batches(
                db,
                match_id=self._match_id,
                batch_size=self._batch_size,
                flush_interval_seconds=self._flush_interval,
            )
        outcome = process_one_commentary_job(self._session_factory, self._provider)
        if outcome and int(outcome.get("upgraded", 0)) > 0:
            return int(outcome["upgraded"])
        return 0

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="commentary-worker")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        await asyncio.to_thread(self.release_leadership)

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            if not self.is_leader:
                try:
                    if not await asyncio.to_thread(self.try_acquire_leadership):
                        try:
                            await asyncio.wait_for(
                                self._stop_event.wait(), timeout=self._leader_retry
                            )
                            break
                        except TimeoutError:
                            continue
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error("Commentary leadership error: %s", exc)
                    await asyncio.sleep(self._leader_retry)
                    continue

            try:
                upgraded = await asyncio.to_thread(self._run_cycle_sync)
                if upgraded > 0 and self._on_commit is not None:
                    self._on_commit()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Commentary worker tick error: %s", exc)

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._poll_interval)
                break
            except TimeoutError:
                continue
