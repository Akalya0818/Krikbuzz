from __future__ import annotations

import asyncio
import os
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings
from app.db.models import WSOutbox
from app.main import create_app
from app.realtime.hub import MatchWebSocketHub, SessionState
from app.realtime.outbox_dispatcher import BallOutboxDispatcher
from app.services.match_seed import ensure_demo_match_seeded
from app.services.match_service import advance_match_delivery

PG_URL = os.getenv("LIVE_POSTGRES_TEST_URL")

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="Set LIVE_POSTGRES_TEST_URL to run live PostgreSQL 16 WebSocket tests.",
)


def _cleanup_match(session, match_id: str) -> None:
    session.execute(text("DELETE FROM ws_outbox WHERE match_id = :m"), {"m": match_id})
    session.execute(text("DELETE FROM ai_commentary WHERE match_id = :m"), {"m": match_id})
    session.execute(text("DELETE FROM deliveries WHERE match_id = :m"), {"m": match_id})
    session.execute(
        text(
            "DELETE FROM over_summaries WHERE innings_id IN ("
            "  SELECT i.id FROM innings i "
            "  JOIN match_cycles c ON c.id = i.cycle_id "
            "  WHERE c.match_id = :m"
            ")"
        ),
        {"m": match_id},
    )
    session.execute(
        text(
            "DELETE FROM innings WHERE cycle_id IN ("
            "  SELECT id FROM match_cycles WHERE match_id = :m"
            ")"
        ),
        {"m": match_id},
    )
    session.execute(text("DELETE FROM match_cycles WHERE match_id = :m"), {"m": match_id})
    session.execute(text("DELETE FROM matches WHERE id = :m"), {"m": match_id})
    session.commit()


class FakeWebSocket:
    """Async stub WebSocket recording sent payloads and optional send delay."""

    def __init__(self, *, send_delay: float = 0.0) -> None:
        self.sent: list[dict] = []
        self.closed_code: int | None = None
        self.send_delay = send_delay

    async def send_json(self, data: dict) -> None:
        if self.send_delay > 0:
            await asyncio.sleep(self.send_delay)
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed_code = code


@pytest.fixture()
def pg_engine() -> Engine:
    assert PG_URL is not None
    engine = create_engine(PG_URL, pool_size=6, max_overflow=4, future=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def ws_match(pg_engine: Engine):
    factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
    match_id = f"ws-test-{uuid4().hex[:8]}"
    with factory() as s:
        ensure_demo_match_seeded(s, match_id=match_id, overs_per_innings=6, base_seed=888)
    try:
        yield factory, pg_engine, match_id
    finally:
        with factory() as s:
            _cleanup_match(s, match_id)


def test_ws_validation_and_origin_enforcement(ws_match) -> None:
    factory, _engine, match_id = ws_match
    with factory() as s:
        advance_match_delivery(s, match_id, base_seed=888)
        advance_match_delivery(s, match_id, base_seed=888)

    settings = Settings(
        app_env="test",
        db_check_on_startup=False,
        database_url=PG_URL or "",
        ws_allowed_origins="https://allowed.example.com",
        simulator_enabled=False,
        outbox_enabled=False,
    )
    app = create_app(settings)
    app.state.session_factory = factory

    with TestClient(app) as client:
        # Disallowed Origin -> 1008
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(
                f"/ws?matchId={match_id}", headers={"Origin": "https://evil.example.com"}
            ):
                pass
        assert exc.value.code == 1008

        # Missing matchId, unknown match, invalid since -> 1008
        for qs in (
            "/ws",
            "/ws?matchId=unknown-match",
            f"/ws?matchId={match_id}&since=-1",
            f"/ws?matchId={match_id}&since=abc",
            f"/ws?matchId={match_id}&since=9223372036854775808",
        ):
            with pytest.raises(WebSocketDisconnect) as exc:
                with client.websocket_connect(qs):
                    pass
            assert exc.value.code == 1008

        # Missing Origin allowed (non-browser eval client); since omitted defaults to 0
        with client.websocket_connect(f"/ws?matchId={match_id}") as ws:
            b1 = ws.receive_json()
            b2 = ws.receive_json()
            assert b1["type"] == "ball" and b1["seq"] == 1
            assert b2["type"] == "ball" and b2["seq"] == 2

        # Allowed Origin accepted; since=1 replays only seq=2
        with client.websocket_connect(
            f"/ws?matchId={match_id}&since=1",
            headers={"Origin": "https://allowed.example.com"},
        ) as ws:
            b = ws.receive_json()
            assert b["type"] == "ball" and b["seq"] == 2

        # Disconnect cleanup leaves zero active sessions
        assert app.state.ws_hub.active_connections == 0


def test_prolonged_replay_over_256_and_live_race_handoff(ws_match) -> None:
    factory, _engine, match_id = ws_match
    with factory() as s:
        for _ in range(270):
            advance_match_delivery(s, match_id, base_seed=888)

    async def scenario() -> None:
        hub = MatchWebSocketHub(
            session_factory=factory,
            live_queue_maxsize=256,
            replay_chunk_size=50,
            heartbeat_seconds=10.0,
        )
        ws = FakeWebSocket(send_delay=0.0005)
        session = await hub.register_and_start(match_id, ws, since=0)  # type: ignore[arg-type]

        # Broadcast live balls DURING active replay & drain handoff
        for _ in range(5):
            with factory() as s:
                ev = advance_match_delivery(s, match_id, base_seed=888)
            await hub.broadcast(match_id, ev)
            await asyncio.sleep(0.01)

        # Wait until client transitions LIVE and sends all 275 balls (Windows ~15ms timer)
        for _ in range(400):
            if session.last_sent_seq >= 275 and session.state == SessionState.LIVE:
                break
            await asyncio.sleep(0.02)

        assert ws.closed_code is None
        assert session.state == SessionState.LIVE
        seqs = [m["seq"] for m in ws.sent if m.get("type") == "ball"]
        assert seqs == list(range(1, 276))
        await hub.unregister(session)
        assert hub.active_connections == 0

    asyncio.run(scenario())


def test_slow_client_isolated_without_delaying_healthy_client(ws_match) -> None:
    factory, _engine, match_id = ws_match

    async def scenario() -> None:
        hub = MatchWebSocketHub(
            session_factory=factory,
            live_queue_maxsize=4,
            send_timeout_seconds=0.3,
            heartbeat_seconds=10.0,
        )
        slow_ws = FakeWebSocket(send_delay=2.0)
        fast_ws = FakeWebSocket(send_delay=0.0)
        slow = await hub.register_and_start(match_id, slow_ws, since=0)  # type: ignore[arg-type]
        fast = await hub.register_and_start(match_id, fast_ws, since=0)  # type: ignore[arg-type]

        for _ in range(40):
            if slow.state == SessionState.LIVE and fast.state == SessionState.LIVE:
                break
            await asyncio.sleep(0.02)

        t0 = asyncio.get_running_loop().time()
        for seq in range(1, 10):
            await hub.broadcast(match_id, {"type": "ball", "seq": seq})
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.15)
        elapsed = asyncio.get_running_loop().time() - t0

        fast_seqs = [m["seq"] for m in fast_ws.sent if m.get("type") == "ball"]
        assert fast_seqs == list(range(1, 10))
        assert elapsed < 0.5

        await asyncio.sleep(0.35)
        assert slow.slow_close is True or slow_ws.closed_code == 1013
        assert hub.slow_client_closes >= 1

        await hub.unregister(slow)
        await hub.unregister(fast)

    asyncio.run(scenario())


def test_heartbeat_ping_does_not_disturb_ball_order(ws_match) -> None:
    factory, _engine, match_id = ws_match

    async def scenario() -> None:
        hub = MatchWebSocketHub(
            session_factory=factory,
            heartbeat_seconds=0.08,
            send_timeout_seconds=2.0,
        )
        ws = FakeWebSocket()
        session = await hub.register_and_start(match_id, ws, since=0)  # type: ignore[arg-type]
        await asyncio.sleep(0.2)
        await hub.broadcast(match_id, {"type": "ball", "seq": 1})
        await asyncio.sleep(0.05)
        types = [m["type"] for m in ws.sent]
        assert "ping" in types
        assert [m["seq"] for m in ws.sent if m["type"] == "ball"] == [1]
        await hub.unregister(session)

    asyncio.run(scenario())


def test_outbox_head_of_line_retry_recovery_and_poison_halt(ws_match) -> None:
    factory, engine, match_id = ws_match
    with factory() as s:
        advance_match_delivery(s, match_id, base_seed=888)
        advance_match_delivery(s, match_id, base_seed=888)

    async def scenario() -> None:
        hub = MatchWebSocketHub(session_factory=factory)
        ws = FakeWebSocket()
        session = await hub.register_and_start(match_id, ws, since=0)  # type: ignore[arg-type]
        for _ in range(30):
            if session.state == SessionState.LIVE:
                break
            await asyncio.sleep(0.02)

        # Commit seq 3 & 4 WITHOUT issuing any wake signal
        with factory() as s:
            advance_match_delivery(s, match_id, base_seed=888)
            advance_match_delivery(s, match_id, base_seed=888)

        d1 = BallOutboxDispatcher(
            engine=engine,
            session_factory=factory,
            hub=hub,
            poll_interval_seconds=0.1,
            advisory_lock_key=202612219991,
        )
        d2 = BallOutboxDispatcher(
            engine=engine,
            session_factory=factory,
            hub=hub,
            poll_interval_seconds=0.1,
            advisory_lock_key=202612219991,
        )
        assert d1.try_acquire_leadership() is True
        assert d2.try_acquire_leadership() is False

        # Transient failure on head seq=1 MUST prevent seq=2,3,4 from leapfrogging!
        # Scope test to our match_id by marking unrelated rows published? No, mock hub.broadcast.
        sent_seqs: list[int] = []
        fail_once = {"flag": True}
        orig_broadcast = hub.broadcast

        async def flaky_broadcast(mid: str, ev: dict) -> None:
            if mid == match_id and ev.get("seq") == 1 and fail_once["flag"]:
                fail_once["flag"] = False
                raise RuntimeError("transient hub error")
            if mid == match_id:
                sent_seqs.append(int(ev["seq"]))
            await orig_broadcast(mid, ev)

        with patch.object(hub, "broadcast", side_effect=flaky_broadcast):
            await d1.dispatch_once()
            # seq=1 failed -> NONE of 2,3,4 may have been sent!
            assert sent_seqs == []

            # Push next_retry_at into the past so retry runs immediately
            with factory() as s:
                s.execute(
                    text(
                        "UPDATE ws_outbox SET next_retry_at = now() - interval '1 second' "
                        "WHERE match_id = :m"
                    ),
                    {"m": match_id},
                )
                s.commit()

            await d1.dispatch_once()
            assert sent_seqs == [1, 2, 3, 4]

        # Simulate mark_published_at failure -> row stays unpublished and retry is duplicate-safe
        with factory() as s:
            advance_match_delivery(s, match_id, base_seed=888)  # seq=5
        with patch.object(d1, "_mark_published_sync", side_effect=RuntimeError("db blip")):
            await d1.dispatch_once()
        # seq=5 still unpublished -> retry publishes and marks published
        await d1.dispatch_once()
        with factory() as s:
            r5 = s.execute(
                select(WSOutbox).where(
                    WSOutbox.match_id == match_id,
                    WSOutbox.seq == 5,
                    WSOutbox.event_type == "ball",
                )
            ).scalar_one()
            assert r5.published_at is not None

        # Poison row halts head-of-line & increments poison_events
        with factory() as s:
            s.add(
                WSOutbox(
                    match_id=match_id,
                    idempotency_key=f"ball:{match_id}:999",
                    seq=999,
                    event_type="ball",
                    payload={"type": "corrupt"},
                )
            )
            s.commit()
        await d1.dispatch_once()
        assert d1.poison_events >= 1

        d1.release_leadership()
        assert d2.try_acquire_leadership() is True
        d2.release_leadership()
        await hub.unregister(session)

    asyncio.run(scenario())
