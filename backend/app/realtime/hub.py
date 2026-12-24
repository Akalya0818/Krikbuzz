from __future__ import annotations

import asyncio
import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from fastapi import WebSocket
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import AICommentary, Delivery, Innings, Match, MatchCycle, Player, Team
from app.services.match_queries import _build_ball_event_from_row

logger = logging.getLogger(__name__)


class SessionState(Enum):
    REPLAYING = "replaying"
    DRAINING = "draining"
    LIVE = "live"
    CLOSED = "closed"


@dataclass(slots=True)
class ReplayLookups:
    high_water_mark: int
    cycle_numbers: dict[UUID, int]
    innings_meta: dict[UUID, tuple[int, UUID, UUID, int | None]]
    team_codes: dict[UUID, str]
    player_names: dict[UUID, str]


@dataclass(slots=True)
class ClientSession:
    session_id: str
    match_id: str
    websocket: WebSocket
    since: int
    live_queue_maxsize: int
    state: SessionState = SessionState.REPLAYING
    state_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    live_buffer: deque[dict[str, Any]] = field(default_factory=deque)
    send_queue: asyncio.Queue[dict[str, Any]] = field(init=False)
    last_sent_seq: int = 0
    slow_close: bool = False
    writer_task: asyncio.Task[None] | None = None

    def __post_init__(self) -> None:
        self.send_queue = asyncio.Queue(maxsize=self.live_queue_maxsize)
        self.last_sent_seq = self.since


def _fetch_replay_lookups_sync(
    session_factory: sessionmaker[Session], match_id: str
) -> ReplayLookups:
    """Short-lived DB read: capture committed HWM and bulk-load match metadata."""
    with session_factory() as db:
        match = db.execute(select(Match).where(Match.id == match_id)).scalar_one_or_none()
        if match is None:
            return ReplayLookups(0, {}, {}, {}, {})
        hwm = int(
            db.execute(
                select(func.coalesce(func.max(Delivery.seq), 0)).where(
                    Delivery.match_id == match_id
                )
            ).scalar_one()
        )
        teams = (
            db.execute(select(Team).where(Team.id.in_([match.team_a_id, match.team_b_id])))
            .scalars()
            .all()
        )
        team_codes = {t.id: t.short_code for t in teams}
        players = (
            db.execute(select(Player).where(Player.team_id.in_([match.team_a_id, match.team_b_id])))
            .scalars()
            .all()
        )
        player_names = {p.id: p.name for p in players}
        cycles = (
            db.execute(select(MatchCycle).where(MatchCycle.match_id == match_id)).scalars().all()
        )
        cycle_numbers = {c.id: c.cycle_number for c in cycles}
        innings_meta: dict[UUID, tuple[int, UUID, UUID, int | None]] = {}
        if cycle_numbers:
            for inn in db.execute(
                select(Innings).where(Innings.cycle_id.in_(list(cycle_numbers.keys())))
            ).scalars():
                innings_meta[inn.id] = (
                    inn.innings_no,
                    inn.batting_team_id,
                    inn.bowling_team_id,
                    inn.target_runs,
                )
        return ReplayLookups(hwm, cycle_numbers, innings_meta, team_codes, player_names)


def _fetch_replay_chunk_sync(
    session_factory: sessionmaker[Session],
    match_id: str,
    after_seq: int,
    hwm: int,
    chunk_size: int,
    lookups: ReplayLookups,
) -> list[dict[str, Any]]:
    """Short-lived DB read for one bounded keyset chunk (immutable deliveries)."""
    with session_factory() as db:
        rows = db.execute(
            select(Delivery, AICommentary.source, AICommentary.text)
            .outerjoin(AICommentary, AICommentary.delivery_id == Delivery.id)
            .where(
                Delivery.match_id == match_id,
                Delivery.seq > after_seq,
                Delivery.seq <= hwm,
            )
            .order_by(Delivery.seq.asc())
            .limit(chunk_size)
        ).all()
        return [
            _build_ball_event_from_row(
                delivery=d,
                commentary_source=c_src,
                commentary_text=c_txt,
                cycle_numbers=lookups.cycle_numbers,
                innings_meta=lookups.innings_meta,
                team_codes=lookups.team_codes,
                player_names=lookups.player_names,
            )
            for d, c_src, c_txt in rows
        ]


class MatchWebSocketHub:
    """Match-scoped WebSocket hub with subscribe-first replay & single writer per client."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        live_queue_maxsize: int = 256,
        replay_chunk_size: int = 200,
        replay_concurrency: int = 4,
        heartbeat_seconds: float = 15.0,
        send_timeout_seconds: float = 5.0,
        event_bridge: Any | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._live_queue_maxsize = live_queue_maxsize
        self._replay_chunk_size = replay_chunk_size
        self._replay_semaphore = asyncio.Semaphore(replay_concurrency)
        self._heartbeat_seconds = heartbeat_seconds
        self._send_timeout_seconds = send_timeout_seconds
        self._event_bridge = event_bridge
        self._sessions_lock = asyncio.Lock()
        self._sessions: dict[str, dict[str, ClientSession]] = {}
        self._closing = False
        self.slow_client_closes = 0

    def set_event_bridge(self, event_bridge: Any | None) -> None:
        self._event_bridge = event_bridge

    @property
    def active_connections(self) -> int:
        return sum(len(m) for m in self._sessions.values())

    async def register_and_start(
        self,
        match_id: str,
        websocket: WebSocket,
        since: int,
    ) -> ClientSession:
        """Subscribe client in REPLAYING state BEFORE any replay query executes."""
        session = ClientSession(
            session_id=uuid4().hex[:12],
            match_id=match_id,
            websocket=websocket,
            since=since,
            live_queue_maxsize=self._live_queue_maxsize,
        )
        async with self._sessions_lock:
            if self._closing:
                session.state = SessionState.CLOSED
                await self._safe_close(websocket, 1001, "Server shutting down")
                return session
            self._sessions.setdefault(match_id, {})[session.session_id] = session

        logger.info(
            "WS connected (match_id=%s, session=%s, since=%d, active=%d)",
            match_id,
            session.session_id,
            since,
            self.active_connections,
        )
        session.writer_task = asyncio.create_task(
            self._writer_loop(session),
            name=f"ws-writer-{match_id}-{session.session_id}",
        )
        return session

    async def unregister(self, session: ClientSession) -> None:
        async with session.state_lock:
            session.state = SessionState.CLOSED
            session.live_buffer.clear()
        async with self._sessions_lock:
            bucket = self._sessions.get(session.match_id)
            if bucket is not None:
                bucket.pop(session.session_id, None)
                if not bucket:
                    self._sessions.pop(session.match_id, None)
        task = session.writer_task
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        logger.info(
            "WS disconnected (match_id=%s, session=%s, last_sent_seq=%d, active=%d)",
            session.match_id,
            session.session_id,
            session.last_sent_seq,
            self.active_connections,
        )

    async def broadcast_local(self, match_id: str, event: dict[str, Any]) -> None:
        """Non-blocking fan-out strictly to clients connected to THIS backend instance."""
        if self._closing:
            return
        async with self._sessions_lock:
            targets = list(self._sessions.get(match_id, {}).values())

        for session in targets:
            await self._enqueue_event(session, event)

    async def broadcast(self, match_id: str, event: dict[str, Any]) -> None:
        """Fan out locally AND publish to sibling instances via optional Redis bridge."""
        await self.broadcast_local(match_id, event)
        if self._event_bridge is not None and not self._closing:
            await self._event_bridge.publish(match_id, event)

    async def _enqueue_event(self, session: ClientSession, event: dict[str, Any]) -> None:
        async with session.state_lock:
            if session.state == SessionState.CLOSED or session.slow_close:
                return
            if session.state in (SessionState.REPLAYING, SessionState.DRAINING):
                if len(session.live_buffer) >= self._live_queue_maxsize:
                    session.slow_close = True
                    self.slow_client_closes += 1
                    logger.warning(
                        "WS slow client live_buffer full; scheduling close 1013 "
                        "(match_id=%s, session=%s, last_sent_seq=%d)",
                        session.match_id,
                        session.session_id,
                        session.last_sent_seq,
                    )
                    return
                session.live_buffer.append(event)
                return
            # LIVE state: bounded non-blocking enqueue
            try:
                session.send_queue.put_nowait(event)
            except asyncio.QueueFull:
                session.slow_close = True
                self.slow_client_closes += 1
                logger.warning(
                    "WS slow client send_queue full; scheduling close 1013 "
                    "(match_id=%s, session=%s, last_sent_seq=%d)",
                    session.match_id,
                    session.session_id,
                    session.last_sent_seq,
                )

    async def _send_event_if_new(self, session: ClientSession, event: dict[str, Any]) -> None:
        """Single-writer send with seq-based dedup. Updates last_sent_seq ONLY after send."""
        if event.get("type") == "ball":
            seq = int(event["seq"])
            if seq <= session.last_sent_seq:
                return
            await asyncio.wait_for(
                session.websocket.send_json(event),
                timeout=self._send_timeout_seconds,
            )
            session.last_sent_seq = seq
            return

        await asyncio.wait_for(
            session.websocket.send_json(event),
            timeout=self._send_timeout_seconds,
        )

    async def _safe_close(self, websocket: WebSocket, code: int, reason: str) -> None:
        try:
            await asyncio.wait_for(websocket.close(code=code, reason=reason), timeout=1.0)
        except Exception:
            pass

    async def _writer_loop(self, session: ClientSession) -> None:
        """ONLY task permitted to call websocket.send_json for this client."""
        try:
            # Phase 1: REPLAYING (short-lived DB sessions behind concurrency semaphore).
            async with self._replay_semaphore:
                lookups = await asyncio.to_thread(
                    _fetch_replay_lookups_sync,
                    self._session_factory,
                    session.match_id,
                )
            hwm = lookups.high_water_mark
            logger.info(
                "WS replay start (match_id=%s, session=%s, since=%d, hwm=%d)",
                session.match_id,
                session.session_id,
                session.since,
                hwm,
            )

            cursor = session.since
            while cursor < hwm:
                if session.slow_close:
                    await self._safe_close(session.websocket, 1013, "Slow consumer")
                    return
                async with self._replay_semaphore:
                    chunk = await asyncio.to_thread(
                        _fetch_replay_chunk_sync,
                        self._session_factory,
                        session.match_id,
                        cursor,
                        hwm,
                        self._replay_chunk_size,
                        lookups,
                    )
                if not chunk:
                    break
                for event in chunk:
                    # Direct awaited send provides natural replay backpressure (never hits 256 cap).
                    await self._send_event_if_new(session, event)
                    cursor = int(event["seq"])

            logger.info(
                "WS replay end (match_id=%s, session=%s, last_sent_seq=%d)",
                session.match_id,
                session.session_id,
                session.last_sent_seq,
            )

            # Phase 2: DRAINING -> LIVE protected by explicit session.state_lock loop.
            while True:
                async with session.state_lock:
                    if session.state == SessionState.CLOSED:
                        return
                    if session.slow_close:
                        await self._safe_close(session.websocket, 1013, "Slow consumer")
                        return
                    session.state = SessionState.DRAINING
                    if not session.live_buffer:
                        # No buffered predecessor remains; atomically transition to LIVE.
                        session.state = SessionState.LIVE
                        break
                    batch = list(session.live_buffer)
                    session.live_buffer.clear()

                for event in batch:
                    await self._send_event_if_new(session, event)

            logger.info(
                "WS live (match_id=%s, session=%s, last_sent_seq=%d)",
                session.match_id,
                session.session_id,
                session.last_sent_seq,
            )

            # Phase 3: LIVE (single writer handles steady-state sends + JSON ping heartbeats).
            while True:
                if session.slow_close:
                    await self._safe_close(session.websocket, 1013, "Slow consumer")
                    return
                try:
                    event = await asyncio.wait_for(
                        session.send_queue.get(),
                        timeout=self._heartbeat_seconds,
                    )
                except TimeoutError:
                    if session.slow_close:
                        await self._safe_close(session.websocket, 1013, "Slow consumer")
                        return
                    ping = {"type": "ping", "ts": datetime.now(UTC).isoformat()}
                    await asyncio.wait_for(
                        session.websocket.send_json(ping),
                        timeout=self._send_timeout_seconds,
                    )
                    continue

                await self._send_event_if_new(session, event)
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            self.slow_client_closes += 1
            logger.warning(
                "WS send timeout; closing slow client 1013 (match_id=%s, session=%s)",
                session.match_id,
                session.session_id,
            )
            await self._safe_close(session.websocket, 1013, "Send timeout")
        except Exception:
            # Normal client disconnect or socket reset
            pass
        finally:
            async with session.state_lock:
                session.state = SessionState.CLOSED

    async def shutdown(self) -> None:
        self._closing = True
        async with self._sessions_lock:
            all_sessions = [s for bucket in self._sessions.values() for s in bucket.values()]
            self._sessions.clear()

        for session in all_sessions:
            async with session.state_lock:
                session.state = SessionState.CLOSED
                session.live_buffer.clear()
            await self._safe_close(session.websocket, 1001, "Server shutting down")
            if session.writer_task is not None and not session.writer_task.done():
                session.writer_task.cancel()
                try:
                    await session.writer_task
                except asyncio.CancelledError:
                    pass
