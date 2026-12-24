"""Module 21 — Repeatable 50-Client WebSocket & HTTP Load / Reconnect Validation Harness.

Modes:
  --mode inprocess : Exercises the REAL FastAPI app & MatchWebSocketHub directly (no Docker needed).
  --mode live      : Exercises a running HTTP/WS server (e.g., Docker Compose on localhost:8000).

Outputs machine-readable JSON summary when --json-out is passed.
Zero hardcoded secrets. Zero mutations to production/demo data.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx

_BACKEND_ROOT = str(Path(__file__).resolve().parents[1])
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.realtime.hub import MatchWebSocketHub, ReplayLookups, SessionState  # noqa: E402


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 3)


def make_ball_event(match_id: str, seq: int) -> dict[str, Any]:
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


class SimulatedWebSocket:
    """In-memory WebSocket transport matching FastAPI's send_json/close interface."""

    def __init__(self, *, slow_delay_s: float = 0.0) -> None:
        self.slow_delay_s = slow_delay_s
        self.sent: list[dict[str, Any]] = []
        self.recv_timestamps: list[float] = []
        self.closed_code: int | None = None
        self.closed_reason: str | None = None

    async def send_json(self, payload: dict[str, Any]) -> None:
        if self.slow_delay_s > 0:
            await asyncio.sleep(self.slow_delay_s)
        self.sent.append(payload)
        self.recv_timestamps.append(time.perf_counter())

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed_code = code
        self.closed_reason = reason


async def _wait_all_live(sessions: list[Any], timeout_s: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if all(s.state == SessionState.LIVE for s in sessions):
            return
        await asyncio.sleep(0.01)
    not_live = sum(1 for s in sessions if s.state != SessionState.LIVE)
    raise TimeoutError(f"{not_live} sessions did not reach LIVE within {timeout_s}s")


async def run_inprocess_benchmark(*, num_clients: int, balls_per_phase: int) -> dict[str, Any]:
    match_id = "m21-isolated-bench"
    history: list[dict[str, Any]] = [make_ball_event(match_id, s) for s in range(1, 6)]

    def fake_lookups(_sf: Any, _mid: str) -> ReplayLookups:
        hwm = history[-1]["seq"] if history else 0
        return ReplayLookups(hwm, {}, {}, {}, {})

    def fake_chunk(
        _sf: Any,
        _mid: str,
        after_seq: int,
        hwm: int,
        chunk_size: int,
        _lookups: ReplayLookups,
    ) -> list[dict[str, Any]]:
        rows = [e for e in history if after_seq < e["seq"] <= hwm]
        return rows[:chunk_size]

    results: dict[str, Any] = {
        "mode": "inprocess",
        "timestamp": datetime.now(UTC).isoformat(),
        "numClients": num_clients,
        "scenarios": {},
        "http": {},
    }

    with (
        patch("app.realtime.hub._fetch_replay_lookups_sync", side_effect=fake_lookups),
        patch("app.realtime.hub._fetch_replay_chunk_sync", side_effect=fake_chunk),
    ):
        # --- Scenario A: 50 concurrent clients normal live operation ---
        hub = MatchWebSocketHub(
            session_factory=None,  # type: ignore[arg-type]
            live_queue_maxsize=256,
            replay_chunk_size=100,
            replay_concurrency=8,
            heartbeat_seconds=30.0,
            send_timeout_seconds=5.0,
        )
        sockets_a = [SimulatedWebSocket() for _ in range(num_clients)]
        sessions_a = [await hub.register_and_start(match_id, ws, since=5) for ws in sockets_a]
        await _wait_all_live(sessions_a)

        send_times: dict[int, float] = {}
        for seq in range(6, 6 + balls_per_phase):
            ev = make_ball_event(match_id, seq)
            history.append(ev)
            send_times[seq] = time.perf_counter()
            await hub.broadcast(match_id, ev)

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if all(len(ws.sent) >= balls_per_phase for ws in sockets_a):
                break
            await asyncio.sleep(0.01)

        latencies_ms: list[float] = []
        missing_a = 0
        dupes_a = 0
        ooo_a = 0
        for ws in sockets_a:
            seen: set[int] = set()
            prev = 5
            for ev, rts in zip(ws.sent, ws.recv_timestamps, strict=True):
                if ev.get("type") != "ball":
                    continue
                s = int(ev["seq"])
                if s in seen:
                    dupes_a += 1
                    continue
                if s < prev:
                    ooo_a += 1
                prev = s
                seen.add(s)
                if s in send_times:
                    latencies_ms.append(max(0.0, (rts - send_times[s]) * 1000.0))
            missing_a += balls_per_phase - len(seen)

        results["scenarios"]["A_normal_50_clients"] = {
            "pass": missing_a == 0 and dupes_a == 0 and ooo_a == 0,
            "connected": len(sessions_a),
            "expectedEvents": num_clients * balls_per_phase,
            "receivedEvents": num_clients * balls_per_phase - missing_a,
            "missing": missing_a,
            "duplicates": dupes_a,
            "outOfOrder": ooo_a,
            "latencyP50Ms": percentile(latencies_ms, 50),
            "latencyP95Ms": percentile(latencies_ms, 95),
            "latencyP99Ms": percentile(latencies_ms, 99),
            "latencyMaxMs": round(max(latencies_ms), 3) if latencies_ms else 0.0,
        }

        # --- Scenario B: Partial disconnect (20/50) & exact cursor recovery ---
        drop_count = min(20, num_clients // 2)
        dropped_cursors: list[int] = []
        for i in range(drop_count):
            dropped_cursors.append(sessions_a[i].last_sent_seq)
            await hub.unregister(sessions_a[i])

        mid_start = history[-1]["seq"] + 1
        mid_seqs = list(range(mid_start, mid_start + 5))
        for seq in mid_seqs:
            ev = make_ball_event(match_id, seq)
            history.append(ev)
            await hub.broadcast(match_id, ev)

        # Reconnect dropped clients using their saved cursor
        reconn_sockets = [SimulatedWebSocket() for _ in range(drop_count)]
        reconn_sessions = [
            await hub.register_and_start(match_id, reconn_sockets[i], since=dropped_cursors[i])
            for i in range(drop_count)
        ]
        await _wait_all_live(reconn_sessions)

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if all(s.last_sent_seq >= mid_seqs[-1] for s in reconn_sessions):
                break
            await asyncio.sleep(0.01)

        reconn_missing = sum(
            len(set(mid_seqs) - {int(e["seq"]) for e in ws.sent if e.get("type") == "ball"})
            for ws in reconn_sockets
        )
        reconn_dupes = sum(
            len([e for e in ws.sent if e.get("type") == "ball"])
            - len({int(e["seq"]) for e in ws.sent if e.get("type") == "ball"})
            for ws in reconn_sockets
        )
        healthy_remaining = sessions_a[drop_count:]
        healthy_missing = sum(1 for s in healthy_remaining if s.last_sent_seq < mid_seqs[-1])

        results["scenarios"]["B_partial_disconnect_reconnect"] = {
            "pass": reconn_missing == 0 and reconn_dupes == 0 and healthy_missing == 0,
            "droppedAndReconnected": drop_count,
            "healthyStayedConnected": len(healthy_remaining),
            "reconnectedMissing": reconn_missing,
            "reconnectedDuplicates": reconn_dupes,
            "healthyMissing": healthy_missing,
        }

        # --- Scenario C: Mass disconnect + staggered reconnect ---
        all_active = healthy_remaining + reconn_sessions
        saved_cursor = history[-1]["seq"]
        for s in all_active:
            await hub.unregister(s)
        after_drop = hub.active_connections

        stagger_sockets = [SimulatedWebSocket() for _ in range(num_clients)]
        stagger_sessions = []
        t0_c = time.perf_counter()
        for idx, ws in enumerate(stagger_sockets):
            stagger_sessions.append(await hub.register_and_start(match_id, ws, since=saved_cursor))
            if (idx + 1) % 10 == 0:
                await asyncio.sleep(0.02)  # staggered batches of 10
        await _wait_all_live(stagger_sessions)
        reconnect_ms = (time.perf_counter() - t0_c) * 1000.0
        results["scenarios"]["C_mass_staggered_reconnect"] = {
            "pass": after_drop == 0 and hub.active_connections == num_clients,
            "activeAfterDisconnectAll": after_drop,
            "activeAfterReconnectAll": hub.active_connections,
            "reconnectDurationMs": round(reconnect_ms, 2),
        }

        # --- Scenario E: Interleaved non-ball event lanes preserve ball-only cursor ---
        cursor_before = stagger_sessions[0].last_sent_seq
        non_ball_events = [
            {"type": "chat", "message": {"id": "c1", "matchId": match_id, "text": "Hi"}},
            {
                "type": "commentary",
                "v": 1,
                "matchId": match_id,
                "seq": cursor_before,
                "source": "ai",
                "model": "test",
                "text": "Good line.",
                "createdAt": datetime.now(UTC).isoformat(),
            },
            {
                "type": "prediction_settled",
                "v": 1,
                "matchId": match_id,
                "seq": cursor_before,
                "over": 1,
            },
            {
                "type": "leaderboard",
                "v": 1,
                "matchId": match_id,
                "seq": cursor_before,
                "entries": [],
            },
            {"type": "ping", "ts": datetime.now(UTC).isoformat()},
        ]
        for ev in non_ball_events:
            await hub.broadcast(match_id, ev)
        await asyncio.sleep(0.15)
        cursor_unchanged = all(s.last_sent_seq == cursor_before for s in stagger_sessions)
        next_ball_seq = cursor_before + 1
        next_ev = make_ball_event(match_id, next_ball_seq)
        history.append(next_ev)
        await hub.broadcast(match_id, next_ev)
        await asyncio.sleep(0.15)
        cursor_advanced = all(s.last_sent_seq == next_ball_seq for s in stagger_sessions)

        results["scenarios"]["E_interleaved_lanes_cursor_isolation"] = {
            "pass": cursor_unchanged and cursor_advanced,
            "cursorBefore": cursor_before,
            "unchangedAfterNonBall": cursor_unchanged,
            "advancedOnNextBall": cursor_advanced,
        }
        await hub.shutdown()

        # --- Scenario D: Slow-client backpressure (5 slow vs 45 healthy) ---
        slow_hub = MatchWebSocketHub(
            session_factory=None,  # type: ignore[arg-type]
            live_queue_maxsize=4,
            replay_chunk_size=100,
            replay_concurrency=8,
            heartbeat_seconds=30.0,
            send_timeout_seconds=0.5,
        )
        slow_count = min(5, num_clients)
        healthy_count = num_clients - slow_count
        slow_sockets = [SimulatedWebSocket(slow_delay_s=0.3) for _ in range(slow_count)]
        healthy_sockets = [SimulatedWebSocket() for _ in range(healthy_count)]
        start_d = history[-1]["seq"]
        slow_sessions = [
            await slow_hub.register_and_start(match_id, ws, since=start_d) for ws in slow_sockets
        ]
        healthy_sessions = [
            await slow_hub.register_and_start(match_id, ws, since=start_d) for ws in healthy_sockets
        ]
        await _wait_all_live(slow_sessions + healthy_sessions)

        burst = 12
        for i in range(1, burst + 1):
            ev = make_ball_event(match_id, start_d + i)
            history.append(ev)
            await slow_hub.broadcast(match_id, ev)
            await asyncio.sleep(0.02)  # allow healthy writers to drain while slow (0.3s) block

        await asyncio.sleep(0.6)
        healthy_delivered = sum(
            1 for s in healthy_sessions if s.last_sent_seq == start_d + burst
        )
        slow_closed = slow_hub.slow_client_closes
        await slow_hub.shutdown()

        results["scenarios"]["D_slow_client_backpressure"] = {
            "pass": slow_closed >= slow_count and healthy_delivered == healthy_count,
            "slowClients": slow_count,
            "healthyClients": healthy_count,
            "slowClientCloses": slow_closed,
            "healthyClientsComplete": healthy_delivered,
        }

    # --- HTTP Load Benchmark (50 concurrent async clients via ASGI transport) ---
    settings = Settings(
        app_env="test",
        db_check_on_startup=False,
        jwt_secret="m21-bench-jwt-secret-with-more-than-32-bytes-0123",
        cors_origins="http://localhost:5173",
        ws_allowed_origins="http://localhost:5173",
        simulator_enabled=False,
        outbox_enabled=False,
        commentary_worker_enabled=False,
        log_level="WARNING",
    )
    app = create_app(settings)
    http_latencies: list[float] = []
    http_errors = 0
    http_total = 0

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://bench.local") as client:
            t_start = time.perf_counter()

            async def worker() -> None:
                nonlocal http_errors, http_total
                for path in ("/api/health", "/api/metrics", "/api/health", "/api/health"):
                    t0 = time.perf_counter()
                    r = await client.get(path)
                    http_latencies.append((time.perf_counter() - t0) * 1000.0)
                    http_total += 1
                    if r.status_code != 200:
                        http_errors += 1

            await asyncio.gather(*[worker() for _ in range(num_clients)])
            elapsed_s = time.perf_counter() - t_start

    results["http"] = {
        "concurrentClients": num_clients,
        "totalRequests": http_total,
        "errors": http_errors,
        "durationSeconds": round(elapsed_s, 3),
        "rps": round(http_total / max(elapsed_s, 0.001), 1),
        "p50Ms": percentile(http_latencies, 50),
        "p95Ms": percentile(http_latencies, 95),
        "p99Ms": percentile(http_latencies, 99),
        "maxMs": round(max(http_latencies), 3) if http_latencies else 0.0,
    }
    return results


async def run_live_http_probe(api_base: str, num_clients: int) -> dict[str, Any]:
    latencies: list[float] = []
    errors = 0
    total = 0
    async with httpx.AsyncClient(base_url=api_base, timeout=10.0) as client:
        t0_all = time.perf_counter()

        async def worker() -> None:
            nonlocal errors, total
            for path in (
                "/api/health",
                "/api/health/ready",
                "/api/matches",
                "/api/matches/demo",
                "/api/matches/demo/leaderboard",
                "/api/matches/demo/chat?limit=20",
                "/api/matches/demo/commentary?limit=20",
                "/api/matches/demo/summaries",
            ):
                t0 = time.perf_counter()
                try:
                    r = await client.get(path)
                    if r.status_code >= 500:
                        errors += 1
                except Exception:
                    errors += 1
                latencies.append((time.perf_counter() - t0) * 1000.0)
                total += 1

        await asyncio.gather(*[worker() for _ in range(num_clients)])
        elapsed = time.perf_counter() - t0_all

    return {
        "apiBase": api_base,
        "concurrentClients": num_clients,
        "totalRequests": total,
        "errors": errors,
        "durationSeconds": round(elapsed, 3),
        "rps": round(total / max(elapsed, 0.001), 1),
        "p50Ms": percentile(latencies, 50),
        "p95Ms": percentile(latencies, 95),
        "p99Ms": percentile(latencies, 99),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["inprocess", "live"], default="inprocess")
    parser.add_argument("--clients", type=int, default=50)
    parser.add_argument("--balls", type=int, default=20)
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()
    logging.disable(logging.ERROR)

    if args.mode == "inprocess":
        report = asyncio.run(
            run_inprocess_benchmark(num_clients=args.clients, balls_per_phase=args.balls)
        )
    else:
        report = asyncio.run(run_live_http_probe(args.api, args.clients))

    formatted = json.dumps(report, indent=2)
    print(formatted)
    if args.json_out:
        Path(args.json_out).write_text(formatted + "\n", encoding="utf-8")

    if args.mode == "inprocess":
        all_ok = (
            all(s["pass"] for s in report["scenarios"].values())
            and report["http"]["errors"] == 0
        )
        raise SystemExit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
