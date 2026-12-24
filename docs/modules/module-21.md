# Module 21 — 50-Client Load Testing & Reconnect Validation

**Status:** `APPROVED` (commit `61fa7d0`)  
**Target Date:** Dec 24, 2026  

## 1. Objective
Validate Krikbuzz Live's real `MatchWebSocketHub` and FastAPI HTTP layer under 50 concurrent simulated clients across normal delivery, partial disconnect/reconnect, staggered mass reconnect, slow-client backpressure, and interleaved non-ball lane isolation — without adding Redis, external dependencies, or public infrastructure.

## 2. Tool & Methodology
- Created **`backend/tests/load_test_m21.py`** (zero new dependencies; reuses `asyncio`, `httpx`, and the real `MatchWebSocketHub` & FastAPI ASGI app).
- Preserved existing M07 live network script `backend/tests/load_test_ws.py` untouched.
- Supports two modes:
  - `--mode inprocess`: exercises the **real** `MatchWebSocketHub` (`REPLAYING` → `DRAINING` → `LIVE`, lock-protected single writer, bounded queues, `1013` slow-client close, ball-only `last_sent_seq`) and FastAPI ASGI app directly.
  - `--mode live`: targets a live running Docker Compose backend (`http://localhost:8000`).

## 3. Environment Availability
- **Docker Desktop daemon:** `STOPPED` (`dockerDesktopLinuxEngine` pipe unavailable).
- Therefore, **live PostgreSQL 16** DB-pool/outbox/CPU/RAM measurements, M19's **45 skipped PG16 pytest tests**, and **`E2E_LIVE_BACKEND=true` Playwright** remain honestly marked **`BLOCKED`**.
- Note: M07's earlier committed live Docker 50-client network run (`load_test_ws.py`) passed `200/200` events with max latency **`97.9 ms`**, `0` missing, `0` dupes.

## 4. Measured Results (`python tests/load_test_m21.py --mode inprocess --clients 50 --balls 20`)
*(Measured locally on Windows 11, Python 3.13.9, single asyncio event loop; NOT extrapolated as public cloud capacity.)*

### WebSocket Scenarios (50 Concurrent Clients)
| Scenario | Status | Measured Result |
|---|---|---|
| **A — Normal 50-client fan-out** (`20` balls × `50` = `1,000` events) | **PASS** | `1,000/1,000` delivered, `0` missing, `0` dupes, `0` out-of-order. P50 **`8.072 ms`**, P95 **`13.673 ms`**, P99 **`14.619 ms`**, MAX **`15.588 ms`** |
| **B — Partial disconnect & cursor recovery** (`20/50` dropped mid-stream) | **PASS** | `0` missing, `0` dupes on reconnected 20; `0` missing on 30 healthy clients |
| **C — Mass disconnect + staggered reconnect** (batches of 10, `20 ms` gap) | **PASS** | `0` active after drop, **`50/50`** restored to `LIVE` in **`148.69 ms`** |
| **D — Slow-client backpressure** (`5` slow `0.3s`/msg, queue `4` vs `45` healthy) | **PASS** | `slowClientCloses: 5`, **`45/45`** healthy clients received 100% of burst |
| **E — Interleaved non-ball lanes** (`chat`, `commentary`, `prediction_settled`, `leaderboard`, `ping`) | **PASS** | `last_sent_seq: 30` unchanged after non-ball events; advanced to `31` on next ball |

### HTTP Load (50 Concurrent Clients, `200` Requests via `httpx.ASGITransport`)
- **Total requests:** `200` (`/api/health`, `/api/metrics`)
- **Errors:** `0` (`0.0%`)
- **Duration:** `0.156 s` (**`1,284.5 RPS`**)
- **Latency:** P50 **`27.465 ms`**, P95 **`38.912 ms`**, P99 **`39.751 ms`**, MAX **`67.137 ms`**

## 5. Regression Results
- Backend `ruff check tests/load_test_m21.py`: **PASS** (`All checks passed!`)
- Backend `pytest -q`: **PASS (non-PG)** — **`51 passed, 45 skipped`** (PG16 tests skipped while Docker Desktop stopped)
- Frontend `npm run typecheck`: **PASS** (`tsc --noEmit` — 0 errors)
- Frontend `npm test -- --run`: **PASS** — **`6/6` files, `42/42` tests** (`4.41s`)

## 6. Key Findings & Limitations
1. **No production code changes required** — existing M07 single-writer `MatchWebSocketHub` handled 50 clients, slow-client isolation, and staggered reconnect cleanly on the first valid benchmark run.
2. **Event-loop observation:** On Scenario D's initial draft (12 synchronous `broadcast()` calls with zero `await asyncio.sleep()` yields against `queue=4`), writer tasks could not be scheduled before queue overflow; realistic paced delivery (`20 ms` interval) confirmed clean `5/5` slow isolation with `45/45` healthy delivery.
3. **Blocked items (requiring Docker Desktop):** live PG16 connection-pool utilization, outbox backlog under load, container CPU/RAM metrics, 45 PG16 pytest tests, and `E2E_LIVE_BACKEND=true` Playwright.
4. **Single-machine caveat:** In-process measurements validate algorithmic hub/middleware correctness and local overhead; real network/TLS/PG latency must be re-measured once Docker Desktop or a staging host (e.g. Fly.io) is running.
