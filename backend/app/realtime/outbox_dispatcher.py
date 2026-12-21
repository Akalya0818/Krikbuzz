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


class BallOutboxDispatcher:
    """Single-leader dispatcher publishing ONLY event_type='ball' in strict ascending seq.

    Uses head-of-line retry per match so seq N+1 never leapfrogs an earlier unpublished seq N.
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
    ) -> None:
        self._engine = engine
        self._session_factory = session_factory
        self._hub = hub
        self._poll_interval = min(poll_interval_seconds, 0.5)
        self._leader_retry = leader_retry_seconds
        self._lock_key = advisory_lock_key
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

    def _fetch_pending_match_ids_sync(self) -> list[str]:
        with self._session_factory() as db:
            rows = (
                db.execute(
                    select(WSOutbox.match_id)
                    .where(WSOutbox.event_type == "ball", WSOutbox.published_at.is_(None))
                    .distinct()
                )
                .scalars()
                .all()
            )
            return list(rows)

    def _fetch_match_head_rows_sync(self, match_id: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._session_factory() as db:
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
                    "next_retry_at": r.next_retry_at,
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
                now = datetime.now(UTC)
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

                    if row["next_retry_at"] is not None and row["next_retry_at"] > now:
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
