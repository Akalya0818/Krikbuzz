from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Engine, func, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import WSOutbox
from app.realtime.hub import MatchWebSocketHub

logger = logging.getLogger(__name__)


def _validate_ball_outbox_row(row: WSOutbox) -> bool:
    payload = row.payload
    if not isinstance(payload, dict):
        return False
    if payload.get("type") != "ball":
        return False
    seq = payload.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int):
        return False
    if row.seq is None or seq != row.seq:
        return False
    return True


def count_unpublished_ball_backlog(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as db:
        return int(
            db.execute(
                select(func.count())
                .select_from(WSOutbox)
                .where(WSOutbox.event_type == "ball", WSOutbox.published_at.is_(None))
            ).scalar_one()
        )


def _validate_non_ball_outbox_row(row: WSOutbox) -> bool:
    payload = row.payload
    if not isinstance(payload, dict):
        return False
    return payload.get("type") == row.event_type


_PREDICTION_EVENT_TYPES = ("prediction_settled", "leaderboard")
_CHAT_EVENT_TYPE = "chat"
_COMMENTARY_EVENT_TYPE = "commentary"
_REQUIRED_CHAT_FIELDS = ("id", "matchId", "userId", "name", "text", "createdAt")


def _validate_commentary_outbox_row(row: WSOutbox) -> bool:
    payload = row.payload
    if not isinstance(payload, dict):
        return False
    if payload.get("type") != "commentary":
        return False
    seq = payload.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
        return False
    if payload.get("source") not in ("ai", "template"):
        return False
    return isinstance(payload.get("text"), str) and bool(payload["text"].strip())


def _validate_chat_outbox_row(row: WSOutbox) -> bool:
    payload = row.payload
    if not isinstance(payload, dict):
        return False
    if payload.get("type") != "chat":
        return False
    msg = payload.get("message")
    if not isinstance(msg, dict):
        return False
    return all(isinstance(msg.get(k), str) and msg.get(k) for k in _REQUIRED_CHAT_FIELDS)


class BallOutboxDispatcher:
    """Single-leader dispatcher publishing ball events head-of-line, then causal non-ball events.

    - Phase 1: event_type='ball' strictly ascending seq per match (no leapfrogging).
    - Phase 2: event_type IN ('prediction_settled', 'leaderboard') only after any causing ball
      (ball.seq <= row.seq) for that match has already been published.
    """

    def __init__(
        self,
        *,
        engine: Engine,
        session_factory: sessionmaker[Session],
        hub: MatchWebSocketHub,
        poll_interval_seconds: float = 0.25,
        leader_retry_seconds: float = 2.0,
        advisory_lock_key: int = 202612210007,
        match_id_filter: str | None = None,
    ) -> None:
        self._engine = engine
        self._session_factory = session_factory
        self._hub = hub
        self._poll_interval = min(poll_interval_seconds, 0.5)
        self._leader_retry = leader_retry_seconds
        self._lock_key = advisory_lock_key
        self._match_id_filter = match_id_filter
        self._wake_event = asyncio.Event()
        self._stop_event = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None
        self._lock_conn: Connection | None = None
        self.is_leader = False
        self.poison_events = 0
        self.dispatched_count = 0

    def notify(self) -> None:
        """Thread-safe post-commit wake signal for the outbox dispatcher."""
        loop = self._loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(self._wake_event.set)
        else:
            self._wake_event.set()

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
                logger.info("Outbox dispatcher acquired leadership (lock_key=%d)", self._lock_key)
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
            logger.info("Outbox dispatcher released leadership (lock_key=%d)", self._lock_key)
        except Exception as exc:
            logger.warning("Failed to release outbox advisory lock: %s", exc)
        finally:
            conn.close()

    def _fetch_pending_non_ball_rows_sync(
        self, match_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Fetch unpublished prediction/leaderboard rows whose causing ball is already published."""
        with self._session_factory() as db:
            db_now = db.execute(select(func.now())).scalar_one()
            rows = (
                db.execute(
                    select(WSOutbox)
                    .where(
                        WSOutbox.match_id == match_id,
                        WSOutbox.event_type.in_(_PREDICTION_EVENT_TYPES),
                        WSOutbox.published_at.is_(None),
                    )
                    .order_by(WSOutbox.id.asc())
                    .limit(limit)
                )
                .scalars()
                .all()
            )
            if not rows:
                return []
            min_unpub_ball_seq = db.execute(
                select(func.min(WSOutbox.seq)).where(
                    WSOutbox.match_id == match_id,
                    WSOutbox.event_type == "ball",
                    WSOutbox.published_at.is_(None),
                )
            ).scalar_one()
            return [
                {
                    "id": r.id,
                    "match_id": r.match_id,
                    "seq": r.seq,
                    "event_type": r.event_type,
                    "payload": r.payload,
                    "attempts": r.attempts,
                    "ready": (r.next_retry_at is None or r.next_retry_at <= db_now),
                    "valid": _validate_non_ball_outbox_row(r),
                    "blocked_by_ball": (
                        min_unpub_ball_seq is not None
                        and r.seq is not None
                        and min_unpub_ball_seq <= r.seq
                    ),
                }
                for r in rows
            ]

    def _fetch_pending_chat_rows_sync(self, match_id: str, limit: int = 50) -> list[dict[str, Any]]:
        """Fetch unpublished chat rows in strict insertion order (never uses seq NULLS LAST)."""
        with self._session_factory() as db:
            db_now = db.execute(select(func.now())).scalar_one()
            rows = (
                db.execute(
                    select(WSOutbox)
                    .where(
                        WSOutbox.match_id == match_id,
                        WSOutbox.event_type == _CHAT_EVENT_TYPE,
                        WSOutbox.published_at.is_(None),
                    )
                    .order_by(WSOutbox.id.asc())
                    .limit(limit)
                )
                .scalars()
                .all()
            )
            return [
                {
                    "id": r.id,
                    "match_id": r.match_id,
                    "seq": r.seq,
                    "event_type": r.event_type,
                    "payload": r.payload,
                    "attempts": r.attempts,
                    "ready": (r.next_retry_at is None or r.next_retry_at <= db_now),
                    "valid": _validate_chat_outbox_row(r),
                }
                for r in rows
            ]

    def _fetch_pending_commentary_rows_sync(
        self, match_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Fetch unpublished commentary update rows strictly ordered by insertion id."""
        with self._session_factory() as db:
            db_now = db.execute(select(func.now())).scalar_one()
            rows = (
                db.execute(
                    select(WSOutbox)
                    .where(
                        WSOutbox.match_id == match_id,
                        WSOutbox.event_type == _COMMENTARY_EVENT_TYPE,
                        WSOutbox.published_at.is_(None),
                    )
                    .order_by(WSOutbox.id.asc())
                    .limit(limit)
                )
                .scalars()
                .all()
            )
            return [
                {
                    "id": r.id,
                    "match_id": r.match_id,
                    "seq": r.seq,
                    "event_type": r.event_type,
                    "payload": r.payload,
                    "attempts": r.attempts,
                    "ready": (r.next_retry_at is None or r.next_retry_at <= db_now),
                    "valid": _validate_commentary_outbox_row(r),
                }
                for r in rows
            ]

    def _fetch_pending_match_ids_sync(self) -> list[str]:
        if self._match_id_filter is not None:
            return [self._match_id_filter]
        with self._session_factory() as db:
            rows = (
                db.execute(
                    select(WSOutbox.match_id)
                    .where(
                        WSOutbox.event_type.in_(
                            (
                                "ball",
                                *_PREDICTION_EVENT_TYPES,
                                _CHAT_EVENT_TYPE,
                                _COMMENTARY_EVENT_TYPE,
                            )
                        ),
                        WSOutbox.published_at.is_(None),
                    )
                    .distinct()
                )
                .scalars()
                .all()
            )
            return list(rows)

    def _fetch_match_head_rows_sync(self, match_id: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._session_factory() as db:
            db_now = db.execute(select(func.now())).scalar_one()
            rows = (
                db.execute(
                    select(WSOutbox)
                    .where(
                        WSOutbox.match_id == match_id,
                        WSOutbox.event_type == "ball",
                        WSOutbox.published_at.is_(None),
                    )
                    .order_by(WSOutbox.seq.asc(), WSOutbox.id.asc())
                    .limit(limit)
                )
                .scalars()
                .all()
            )
            return [
                {
                    "id": r.id,
                    "match_id": r.match_id,
                    "seq": r.seq,
                    "event_type": r.event_type,
                    "payload": r.payload,
                    "attempts": r.attempts,
                    "ready": (r.next_retry_at is None or r.next_retry_at <= db_now),
                    "valid": _validate_ball_outbox_row(r),
                }
                for r in rows
            ]

    def _mark_published_sync(self, row_id: int) -> None:
        with self._session_factory() as db:
            row = db.execute(select(WSOutbox).where(WSOutbox.id == row_id)).scalar_one_or_none()
            if row is not None and row.published_at is None:
                row.published_at = datetime.now(UTC)
                row.attempts = min(row.attempts + 1, 32767)
                db.commit()

    def _mark_retry_sync(self, row_id: int, attempts: int) -> float:
        delay = min(0.25 * (2 ** min(attempts, 5)), 5.0)
        next_at = datetime.now(UTC) + timedelta(seconds=delay)
        with self._session_factory() as db:
            row = db.execute(select(WSOutbox).where(WSOutbox.id == row_id)).scalar_one_or_none()
            if row is not None and row.published_at is None:
                row.attempts = min(row.attempts + 1, 32767)
                row.next_retry_at = next_at
                db.commit()
        return delay

    async def dispatch_once(self) -> int:
        """Process unpublished ball rows strictly head-of-line per match."""
        match_ids = await asyncio.to_thread(self._fetch_pending_match_ids_sync)
        sent = 0
        for match_id in match_ids:
            while not self._stop_event.is_set():
                rows = await asyncio.to_thread(self._fetch_match_head_rows_sync, match_id, 100)
                if not rows:
                    break

                progressed = False
                for row in rows:
                    if not row["valid"]:
                        self.poison_events += 1
                        logger.critical(
                            "POISON outbox ball row halting match head-of-line "
                            "(match_id=%s, outbox_id=%s, seq=%s)",
                            match_id,
                            row["id"],
                            row["seq"],
                        )
                        # Halt this match visibly; never silently skip poison ball rows.
                        progressed = False
                        break

                    if not row["ready"]:
                        # Head row waiting for backoff; do NOT leapfrog later seqs.
                        progressed = False
                        break

                    try:
                        await self._hub.broadcast(match_id, row["payload"])
                    except Exception as exc:
                        delay = await asyncio.to_thread(
                            self._mark_retry_sync, row["id"], row["attempts"]
                        )
                        logger.warning(
                            "Outbox broadcast failed; head-of-line retry scheduled "
                            "(match_id=%s, seq=%s, delay_s=%.2f): %s",
                            match_id,
                            row["seq"],
                            delay,
                            exc,
                        )
                        progressed = False
                        break

                    # Broadcast accepted -> mark published_at.
                    try:
                        await asyncio.to_thread(self._mark_published_sync, row["id"])
                        sent += 1
                        self.dispatched_count += 1
                        progressed = True
                    except Exception as exc:
                        logger.error(
                            "Outbox mark published_at failed after broadcast "
                            "(match_id=%s, seq=%s; clients deduplicate by seq): %s",
                            match_id,
                            row["seq"],
                            exc,
                        )
                        progressed = False
                        break

                if not progressed or len(rows) < 100:
                    break

            # Phase 2: Causal non-ball lane (prediction_settled, leaderboard).
            non_ball_rows = await asyncio.to_thread(
                self._fetch_pending_non_ball_rows_sync, match_id, 50
            )
            for row in non_ball_rows:
                if row["blocked_by_ball"]:
                    # Hold until causing ball (seq <= row.seq) is published.
                    continue
                if not row["valid"]:
                    self.poison_events += 1
                    logger.critical(
                        "POISON outbox %s row (match_id=%s, outbox_id=%s)",
                        row["event_type"],
                        match_id,
                        row["id"],
                    )
                    break
                if not row["ready"]:
                    continue
                try:
                    await self._hub.broadcast(match_id, row["payload"])
                    await asyncio.to_thread(self._mark_published_sync, row["id"])
                    sent += 1
                    self.dispatched_count += 1
                except Exception as exc:
                    await asyncio.to_thread(self._mark_retry_sync, row["id"], row["attempts"])
                    logger.warning(
                        "Outbox non-ball dispatch failed (match_id=%s, type=%s, id=%s): %s",
                        match_id,
                        row["event_type"],
                        row["id"],
                        exc,
                    )

            # Phase 3: Dedicated chat lane (seq=NULL; strictly independent of ball ordering).
            chat_rows = await asyncio.to_thread(self._fetch_pending_chat_rows_sync, match_id, 50)
            for row in chat_rows:
                if not row["valid"]:
                    self.poison_events += 1
                    logger.critical(
                        "POISON outbox chat row (match_id=%s, outbox_id=%s)",
                        match_id,
                        row["id"],
                    )
                    break
                if not row["ready"]:
                    # Preserve deterministic chat order while retrying the head chat row.
                    break
                try:
                    await self._hub.broadcast(match_id, row["payload"])
                    await asyncio.to_thread(self._mark_published_sync, row["id"])
                    sent += 1
                    self.dispatched_count += 1
                except Exception as exc:
                    await asyncio.to_thread(self._mark_retry_sync, row["id"], row["attempts"])
                    logger.warning(
                        "Outbox chat dispatch failed (match_id=%s, id=%s): %s",
                        match_id,
                        row["id"],
                        exc,
                    )
                    break

            # Phase 4: Dedicated commentary lane (never blocks ball/settlement/chat lanes).
            comm_rows = await asyncio.to_thread(
                self._fetch_pending_commentary_rows_sync, match_id, 50
            )
            for row in comm_rows:
                if not row["valid"]:
                    self.poison_events += 1
                    logger.critical(
                        "POISON outbox commentary row (match_id=%s, outbox_id=%s)",
                        match_id,
                        row["id"],
                    )
                    break
                if not row["ready"]:
                    break
                try:
                    await self._hub.broadcast(match_id, row["payload"])
                    await asyncio.to_thread(self._mark_published_sync, row["id"])
                    sent += 1
                    self.dispatched_count += 1
                except Exception as exc:
                    await asyncio.to_thread(self._mark_retry_sync, row["id"], row["attempts"])
                    logger.warning(
                        "Outbox commentary dispatch failed (match_id=%s, id=%s): %s",
                        match_id,
                        row["id"],
                        exc,
                    )
                    break
        return sent

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._loop = asyncio.get_running_loop()
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="outbox-dispatcher")

    async def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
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
                    acquired = await asyncio.to_thread(self.try_acquire_leadership)
                    if not acquired:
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
                    logger.error("Outbox leadership error: %s", exc)
                    await asyncio.sleep(self._leader_retry)
                    continue

            self._wake_event.clear()
            try:
                await self.dispatch_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Outbox dispatch loop error: %s", exc)

            try:
                await asyncio.wait_for(self._wake_event.wait(), timeout=self._poll_interval)
            except TimeoutError:
                continue
