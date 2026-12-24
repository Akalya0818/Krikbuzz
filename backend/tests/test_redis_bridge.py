"""Module 22 — Two-instance Redis Pub/Sub cross-instance integration tests.

Uses two REAL MatchWebSocketHub instances coupled through an in-memory multi-subscriber
PubSubTransport implementing the exact RedisEventBridge contract (zero external Docker needed).
Clearly distinct from live Redis container tests (documented honestly in module-22.md).
"""

from __future__ import annotations

import asyncio
import math
import time
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.realtime.hub import MatchWebSocketHub, ReplayLookups, SessionState
from app.realtime.redis_bridge import MessageHandler, RedisEventBridge


class InMemoryPubSubBroker:
    """Shared broker simulating Redis Pub/Sub fan-out with injectable outages."""

    def __init__(self) -> None:
        self.subscribers: list[tuple[str, MessageHandler]] = []
        self.available = True
        self._outage_events: list[asyncio.Event] = []

    def make_transport(self) -> InMemoryPubSubTransport:
        return InMemoryPubSubTransport(self)

    def set_available(self, available: bool) -> None:
        self.available = available
        if not available:
            for ev in list(self._outage_events):
                ev.set()

    async def publish(self, channel: str, message: str) -> None:
        if not self.available:
            raise ConnectionError("Simulated Redis outage")
        for prefix, handler in list(self.subscribers):
            if channel.startswith(prefix):
                await handler(channel, message)


class InMemoryPubSubTransport:
    def __init__(self, broker: InMemoryPubSubBroker) -> None:
        self._broker = broker

    async def ping(self) -> bool:
        if not self._broker.available:
            raise ConnectionError("Simulated Redis unavailable")
        return True

    async def publish(self, channel: str, message: str) -> None:
        await self._broker.publish(channel, message)

    async def listen(
        self,
        pattern: str,
        on_message: MessageHandler,
        stop_event: asyncio.Event,
    ) -> None:
        prefix = pattern.rstrip("*")
        entry = (prefix, on_message)
        outage = asyncio.Event()
        self._broker.subscribers.append(entry)
        self._broker._outage_events.append(outage)
        try:
            while not stop_event.is_set() and not outage.is_set():
                await asyncio.sleep(0.01)
            if outage.is_set() and not stop_event.is_set():
                raise ConnectionError("Simulated Redis disconnect")
        finally:
            if entry in self._broker.subscribers:
                self._broker.subscribers.remove(entry)
            if outage in self._broker._outage_events:
                self._broker._outage_events.remove(outage)

    async def close(self) -> None:
        return None


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.recv_ts: list[float] = []
        self.closed_code: int | None = None

    async def send_json(self, payload: dict[str, Any]) -> None:
        self.sent.append(payload)
        self.recv_ts.append(time.perf_counter())

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed_code = code


def _ball(match_id: str, seq: int) -> dict[str, Any]:
    return {
        "type": "ball",
        "v": 1,
        "seq": seq,
        "matchId": match_id,
        "cycle": 1,
        "innings": 1,
        "over": (seq - 1) // 6 + 1,
        "ballInOver": (seq - 1) % 6 + 1,
        "deliveryIndex": seq,
        "isLegal": True,
        "extraType": None,
        "runsBatter": 1,
        "runsExtras": 0,
        "totalRuns": 1,
        "isWicket": False,
        "dismissalType": None,
        "scoreboard": {
            "runs": seq,
            "wickets": 0,
            "legalDeliveries": seq,
            "overs": f"{seq // 6}.{seq % 6}",
            "runRate": 6.0,
            "target": None,
        },
        "commentary": None,
        "transition": None,
        "cycleResult": None,
        "createdAt": datetime.now(UTC).isoformat(),
    }


async def _wait_live(sessions: list[Any], timeout_s: float = 3.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if all(s.state == SessionState.LIVE for s in sessions):
            return
        await asyncio.sleep(0.01)
    raise TimeoutError("Sessions did not reach LIVE state")


async def _make_pair(broker: InMemoryPubSubBroker):
    hub_a = MatchWebSocketHub(session_factory=None, heartbeat_seconds=30.0)  # type: ignore[arg-type]
    hub_b = MatchWebSocketHub(session_factory=None, heartbeat_seconds=30.0)  # type: ignore[arg-type]
    bridge_a = RedisEventBridge(
        transport=broker.make_transport(),
        on_remote_event=hub_a.broadcast_local,
        instance_id="backend-a",
        reconnect_base_seconds=0.05,
        reconnect_max_seconds=0.1,
    )
    bridge_b = RedisEventBridge(
        transport=broker.make_transport(),
        on_remote_event=hub_b.broadcast_local,
        instance_id="backend-b",
        reconnect_base_seconds=0.05,
        reconnect_max_seconds=0.1,
    )
    hub_a.set_event_bridge(bridge_a)
    hub_b.set_event_bridge(bridge_b)
    await bridge_a.start()
    await bridge_b.start()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if bridge_a.connected and bridge_b.connected:
            break
        await asyncio.sleep(0.01)
    return hub_a, bridge_a, hub_b, bridge_b


def test_redis_config_guardrails_and_no_secret_in_snapshot() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="test", redis_enabled=True, redis_url="")
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            redis_enabled=True,
            redis_url="",
            database_url="postgresql+psycopg://u:strong-pw@db:5432/krikbuzz",
            jwt_secret="prod-jwt-secret-with-plenty-of-entropy-0123456789",
            cors_origins="https://krikbuzz.example.com",
            ws_allowed_origins="https://krikbuzz.example.com",
        )

    async def _check() -> None:
        broker = InMemoryPubSubBroker()
        bridge = RedisEventBridge(
            transport=broker.make_transport(),
            on_remote_event=lambda _m, _p: asyncio.sleep(0),
            instance_id="inst-a",
        )
        snap = bridge.snapshot()
        assert "redis_url" not in snap
        assert "password" not in str(snap).lower()

    asyncio.run(_check())


def test_scenarios_a_to_f_cross_instance_ordering_failover_and_outage() -> None:
    async def _run() -> None:
        match_id = "m22-demo"
        history: list[dict[str, Any]] = []

        def fake_lookups(_sf: Any, _mid: str) -> ReplayLookups:
            return ReplayLookups(history[-1]["seq"] if history else 0, {}, {}, {}, {})

        def fake_chunk(_sf, _mid, after_seq, hwm, chunk_size, _l):
            return [e for e in history if after_seq < e["seq"] <= hwm][:chunk_size]

        broker = InMemoryPubSubBroker()
        with (
            patch("app.realtime.hub._fetch_replay_lookups_sync", side_effect=fake_lookups),
            patch("app.realtime.hub._fetch_replay_chunk_sync", side_effect=fake_chunk),
        ):
            hub_a, bridge_a, hub_b, bridge_b = await _make_pair(broker)
            try:
                ws_a = FakeWS()
                ws_b = FakeWS()
                sa = await hub_a.register_and_start(match_id, ws_a, since=0)
                sb = await hub_b.register_and_start(match_id, ws_b, since=0)
                await _wait_live([sa, sb])

                # Scenario A: publish on A -> received on BOTH A and B with zero echo duplicate
                ev1 = _ball(match_id, 1)
                history.append(ev1)
                await hub_a.broadcast(match_id, ev1)
                await asyncio.sleep(0.05)
                assert [e["seq"] for e in ws_a.sent] == [1]
                assert [e["seq"] for e in ws_b.sent] == [1]
                assert bridge_a.echo_skipped_count >= 1
                assert bridge_b.received_count == 1

                # Scenario B: interleaved non-ball lanes preserve ball-only cursor on BOTH instances
                for non_ball in (
                    {"type": "chat", "message": {"id": "c1", "matchId": match_id, "text": "Hi"}},
                    {"type": "commentary", "v": 1, "matchId": match_id, "seq": 1, "text": "Nice"},
                    {"type": "leaderboard", "v": 1, "matchId": match_id, "seq": 1, "entries": []},
                ):
                    await hub_a.broadcast(match_id, non_ball)
                await asyncio.sleep(0.05)
                assert sa.last_sent_seq == 1
                assert sb.last_sent_seq == 1

                # Scenario F: duplicate ball publication deduplicated on both instances
                await hub_a.broadcast(match_id, ev1)
                await asyncio.sleep(0.05)
                assert [e["seq"] for e in ws_a.sent if e["type"] == "ball"] == [1]
                assert [e["seq"] for e in ws_b.sent if e["type"] == "ball"] == [1]

                # Scenario C: disconnect from A, reconnect through B using persisted cursor
                saved_cursor = sa.last_sent_seq
                await hub_a.unregister(sa)
                ev2 = _ball(match_id, 2)
                history.append(ev2)
                await hub_b.broadcast(match_id, ev2)
                await asyncio.sleep(0.05)

                ws_reconn = FakeWS()
                sr = await hub_b.register_and_start(match_id, ws_reconn, since=saved_cursor)
                await _wait_live([sr])
                await asyncio.sleep(0.05)
                assert [e["seq"] for e in ws_reconn.sent] == [2]
                assert sr.last_sent_seq == 2

                # Scenario E: Redis outage degrades bridge, local still delivers, then recovers
                broker.set_available(False)
                await asyncio.sleep(0.1)
                ev3 = _ball(match_id, 3)
                history.append(ev3)
                await hub_b.broadcast(match_id, ev3)
                await asyncio.sleep(0.05)
                assert bridge_b.degraded is True
                assert sr.last_sent_seq == 3  # local Instance B still received it

                broker.set_available(True)
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    if bridge_a.connected and bridge_b.connected:
                        break
                    await asyncio.sleep(0.02)
                assert bridge_a.connected is True and bridge_b.connected is True

                # Scenario D: stop Instance A -> client still connects & recovers on Instance B
                ws_a2 = FakeWS()
                sa2 = await hub_a.register_and_start(match_id, ws_a2, since=3)
                await _wait_live([sa2])
                await bridge_a.stop()
                await hub_a.shutdown()
                assert sa2.state == SessionState.CLOSED

                ev4 = _ball(match_id, 4)
                history.append(ev4)
                await hub_b.broadcast(match_id, ev4)
                await asyncio.sleep(0.05)
                ws_failover = FakeWS()
                sf = await hub_b.register_and_start(match_id, ws_failover, since=3)
                await _wait_live([sf])
                await asyncio.sleep(0.05)
                assert [e["seq"] for e in ws_failover.sent] == [4]
            finally:
                await bridge_a.stop()
                await bridge_b.stop()
                await hub_a.shutdown()
                await hub_b.shutdown()

    asyncio.run(_run())


def test_50_client_two_instance_comparative_latency() -> None:
    """25 clients on Instance A + 25 clients on Instance B (50 total) over Redis bridge."""

    async def _run() -> None:
        match_id = "m22-bench"
        history: list[dict[str, Any]] = []

        def fake_lookups(_sf: Any, _mid: str) -> ReplayLookups:
            return ReplayLookups(history[-1]["seq"] if history else 0, {}, {}, {}, {})

        def fake_chunk(_sf, _mid, after_seq, hwm, chunk_size, _l):
            return [e for e in history if after_seq < e["seq"] <= hwm][:chunk_size]

        broker = InMemoryPubSubBroker()
        with (
            patch("app.realtime.hub._fetch_replay_lookups_sync", side_effect=fake_lookups),
            patch("app.realtime.hub._fetch_replay_chunk_sync", side_effect=fake_chunk),
        ):
            hub_a, bridge_a, hub_b, bridge_b = await _make_pair(broker)
            try:
                sockets_a = [FakeWS() for _ in range(25)]
                sockets_b = [FakeWS() for _ in range(25)]
                sa = [await hub_a.register_and_start(match_id, ws, since=0) for ws in sockets_a]
                sb = [await hub_b.register_and_start(match_id, ws, since=0) for ws in sockets_b]
                await _wait_live(sa + sb)

                send_ts: dict[int, float] = {}
                for seq in range(1, 21):
                    ev = _ball(match_id, seq)
                    history.append(ev)
                    send_ts[seq] = time.perf_counter()
                    await hub_a.broadcast(match_id, ev)
                    await asyncio.sleep(0.01)

                await asyncio.sleep(0.2)
                latencies: list[float] = []
                for ws in sockets_a + sockets_b:
                    seqs = [e["seq"] for e in ws.sent if e["type"] == "ball"]
                    assert seqs == list(range(1, 21))
                    for ev, rts in zip(ws.sent, ws.recv_ts, strict=True):
                        latencies.append(max(0.0, (rts - send_ts[ev["seq"]]) * 1000.0))

                ordered = sorted(latencies)
                p50 = ordered[max(0, math.ceil(0.50 * len(ordered)) - 1)]
                p95 = ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]
                p99 = ordered[max(0, math.ceil(0.99 * len(ordered)) - 1)]
                print(
                    f"M22_2INST_50C: 1000/1000 ok, "
                    f"p50={p50:.3f}ms p95={p95:.3f}ms p99={p99:.3f}ms max={max(ordered):.3f}ms"
                )
                assert max(ordered) < 1000.0
            finally:
                await bridge_a.stop()
                await bridge_b.stop()
                await hub_a.shutdown()
                await hub_b.shutdown()

    asyncio.run(_run())
