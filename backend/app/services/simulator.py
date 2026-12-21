from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import Engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.services.match_service import advance_match_delivery

logger = logging.getLogger(__name__)


class DemoMatchSimulator:
    """Single-leader background simulator guarded by a dedicated PG advisory lock."""

    def __init__(
        self,
        *,
        engine: Engine,
        session_factory: sessionmaker[Session],
        match_id: str,
        interval_seconds: float,
        leader_retry_seconds: float,
        advisory_lock_key: int,
        base_seed: int,
        on_commit: Callable[[], None] | None = None,
    ) -> None:
        self._engine = engine
        self._session_factory = session_factory
        self._match_id = match_id
        self._interval = interval_seconds
        self._leader_retry = leader_retry_seconds
        self._lock_key = advisory_lock_key
        self._base_seed = base_seed
        self._on_commit = on_commit
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._lock_conn: Connection | None = None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="krikbuzz-sim")
        self.is_leader = False

    def try_acquire_leadership(self) -> bool:
        """Reserve a dedicated physical connection and acquire session advisory lock."""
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
                logger.info(
                    "Simulator acquired leadership (match_id=%s, lock_key=%d)",
                    self._match_id,
                    self._lock_key,
                )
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
            logger.info(
                "Simulator released leadership (match_id=%s, lock_key=%d)",
                self._match_id,
                self._lock_key,
            )
        except Exception as exc:
            logger.warning("Failed to explicitly unlock advisory lock: %s", exc)
        finally:
            conn.close()

    def _run_one_tick_sync(self) -> dict[str, object]:
        with self._session_factory() as db:
            return advance_match_delivery(db, self._match_id, base_seed=self._base_seed)

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name=f"sim-{self._match_id}")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(self._executor, self.release_leadership)
        self._executor.shutdown(wait=False)

    async def _sleep_or_stop(self, seconds: float) -> bool:
        if seconds <= 0:
            return self._stop_event.is_set()
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=seconds)
            return True
        except TimeoutError:
            return False

    async def _run_loop(self) -> None:
        loop = asyncio.get_running_loop()
        backoff = 1.0
        next_deadline: float | None = None

        while not self._stop_event.is_set():
            if not self.is_leader:
                try:
                    acquired = await loop.run_in_executor(
                        self._executor, self.try_acquire_leadership
                    )
                    if not acquired:
                        logger.debug(
                            "Simulator standby (another leader holds lock %d)",
                            self._lock_key,
                        )
                        if await self._sleep_or_stop(self._leader_retry):
                            break
                        continue
                    # Start immediate monotonic cadence after winning leadership.
                    next_deadline = time.monotonic() + self._interval
                    backoff = 1.0
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error("Simulator leadership check error: %s", exc)
                    if await self._sleep_or_stop(backoff):
                        break
                    backoff = min(backoff * 2.0, 15.0)
                    continue

            t0 = time.monotonic()
            try:
                payload = await loop.run_in_executor(self._executor, self._run_one_tick_sync)
                duration_ms = (time.monotonic() - t0) * 1000.0
                backoff = 1.0
                if self._on_commit is not None:
                    self._on_commit()
                logger.info(
                    "Simulator committed ball "
                    "(match_id=%s, seq=%s, duration_ms=%.1f, transition=%s)",
                    self._match_id,
                    payload.get("seq"),
                    duration_ms,
                    payload.get("transition"),
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                duration_ms = (time.monotonic() - t0) * 1000.0
                logger.error(
                    "Simulator tick failed (match_id=%s, duration_ms=%.1f, backoff=%.1fs): %s",
                    self._match_id,
                    duration_ms,
                    backoff,
                    exc,
                )
                if await self._sleep_or_stop(backoff):
                    break
                backoff = min(backoff * 2.0, 15.0)
                next_deadline = time.monotonic() + self._interval
                continue

            now = time.monotonic()
            if next_deadline is None:
                next_deadline = now + self._interval
            wait_seconds = next_deadline - now
            if wait_seconds < 0:
                logger.warning(
                    "Simulator tick overran schedule by %.1fms (match_id=%s)",
                    -wait_seconds * 1000.0,
                    self._match_id,
                )
                next_deadline = now + self._interval
                wait_seconds = self._interval
            else:
                next_deadline += self._interval

            if await self._sleep_or_stop(wait_seconds):
                break
