"""Real 50+ simultaneous network WebSocket load & latency validator.

Run against the live Docker backend:
    python tests/load_test_ws.py --clients 50 --balls 3
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import time
from datetime import datetime
from urllib.request import urlopen

import websockets


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return ordered[idx]


def get_current_last_seq(api_base: str, match_id: str) -> int:
    with urlopen(f"{api_base}/api/matches/{match_id}", timeout=5) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return int(data["lastSeq"])


async def run_load_test(
    *,
    api_base: str,
    ws_base: str,
    match_id: str,
    num_clients: int,
    target_live_balls: int,
) -> int:
    start_seq = get_current_last_seq(api_base, match_id)
    target_seqs: set[int] = set()
    ws_url = f"{ws_base}/ws?matchId={match_id}&since={start_seq}"

    per_client_latencies: list[float] = []
    per_client_seen: list[set[int]] = [set() for _ in range(num_clients)]
    per_client_raw_dupes: list[int] = [0 for _ in range(num_clients)]
    per_client_out_of_order: list[int] = [0 for _ in range(num_clients)]
    connected_count = 0
    connect_lock = asyncio.Lock()
    all_connected = asyncio.Event()
    targets_ready = asyncio.Event()
    done_event = asyncio.Event()
    finished_clients = 0

    async def client_worker(idx: int) -> None:
        nonlocal connected_count, finished_clients
        last_seq = start_seq
        async with websockets.connect(ws_url, open_timeout=10, ping_interval=None) as ws:
            async with connect_lock:
                connected_count += 1
                if connected_count == num_clients:
                    all_connected.set()

            await targets_ready.wait()
            while len(per_client_seen[idx]) < target_live_balls:
                raw = await asyncio.wait_for(ws.recv(), timeout=30.0)
                recv_ts = time.time()
                msg = json.loads(raw)
                if msg.get("type") != "ball":
                    continue
                seq = int(msg["seq"])
                if seq <= start_seq:
                    continue
                if seq in per_client_seen[idx]:
                    per_client_raw_dupes[idx] += 1
                    continue
                if seq < last_seq:
                    per_client_out_of_order[idx] += 1
                last_seq = seq
                if seq in target_seqs:
                    per_client_seen[idx].add(seq)
                    created_iso = msg["createdAt"]
                    commit_ts = datetime.fromisoformat(
                        created_iso.replace("Z", "+00:00")
                    ).timestamp()
                    per_client_latencies.append(max(0.0, (recv_ts - commit_ts) * 1000.0))

            async with connect_lock:
                finished_clients += 1
                if finished_clients == num_clients:
                    done_event.set()

    # Probe event-loop responsiveness concurrently via /api/health
    health_ms: list[float] = []

    async def health_probe() -> None:
        while not done_event.is_set():
            t0 = time.monotonic()
            await asyncio.to_thread(lambda: urlopen(f"{api_base}/api/health", timeout=3).read())
            health_ms.append((time.monotonic() - t0) * 1000.0)
            await asyncio.sleep(0.5)

    tasks = [asyncio.create_task(client_worker(i)) for i in range(num_clients)]
    probe_task = asyncio.create_task(health_probe())

    await asyncio.wait_for(all_connected.wait(), timeout=15.0)
    # Capture live target seqs STRICTLY after all clients are connected (separates live vs replay).
    live_base = get_current_last_seq(api_base, match_id)
    target_seqs.update(range(live_base + 1, live_base + 1 + target_live_balls))
    targets_ready.set()
    print(
        f"All {connected_count}/{num_clients} clients live (connect_since={start_seq}, "
        f"live_base={live_base}); measuring seqs {sorted(target_seqs)}"
    )
    await asyncio.gather(*tasks)
    done_event.set()
    probe_task.cancel()

    expected = num_clients * target_live_balls
    received = sum(len(s) for s in per_client_seen)
    missing = expected - received
    raw_dupes = sum(per_client_raw_dupes)
    out_of_order = sum(per_client_out_of_order)

    p50 = percentile(per_client_latencies, 50)
    p95 = percentile(per_client_latencies, 95)
    p99 = percentile(per_client_latencies, 99)
    max_ms = max(per_client_latencies) if per_client_latencies else 0.0
    max_health = max(health_ms) if health_ms else 0.0

    print("=== 50-CLIENT LIVE WEBSOCKET LOAD TEST RESULTS ===")
    print(f"Connected clients   : {connected_count}")
    print(f"Expected events     : {expected}")
    print(f"Received events     : {received}")
    print(f"Missing events      : {missing}")
    print(f"Raw duplicates      : {raw_dupes}")
    print(f"Out-of-order events : {out_of_order}")
    print(f"Latency P50         : {p50:.1f} ms")
    print(f"Latency P95         : {p95:.1f} ms")
    print(f"Latency P99         : {p99:.1f} ms")
    print(f"Latency MAX         : {max_ms:.1f} ms")
    print(f"Health probe MAX    : {max_health:.1f} ms")

    ok = missing == 0 and out_of_order == 0 and max_ms < 1000.0
    print(f"VERDICT             : {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--ws", default="ws://localhost:8000")
    parser.add_argument("--match", default="demo")
    parser.add_argument("--clients", type=int, default=50)
    parser.add_argument("--balls", type=int, default=3)
    args = parser.parse_args()
    raise SystemExit(
        asyncio.run(
            run_load_test(
                api_base=args.api,
                ws_base=args.ws,
                match_id=args.match,
                num_clients=args.clients,
                target_live_balls=args.balls,
            )
        )
    )


if __name__ == "__main__":
    main()
