# Module 22 — Redis Scaling & Distributed Real-Time Coordination

**Status:** `APPROVED` (commit `aa93c41`)  
**Target Date:** Dec 25, 2026 *(optional bonus module)*  

## 1. Architectural Decision: Redis Pub/Sub Bridge + PostgreSQL Authority
- **Why Pub/Sub (not Streams):** PostgreSQL + transactional `ws_outbox` already provide durable, ordered, replayable event storage. Redis Streams would duplicate durable storage and create two competing sources of truth.
- **Why no PostgreSQL locks were moved to Redis:**
  - Simulator leadership (`202612210005`), outbox dispatcher leadership (`202612210007`), and commentary worker leadership (`202612210011`) stay on **PostgreSQL session advisory locks**.
  - Chat rate limiting (`5 msg / 10s`) stays on **PostgreSQL `pg_advisory_xact_lock`** + `func.now()` (already multi-instance safe & restart-safe!).
  - Predictions/settlement (`match → cycle → innings` + `UNIQUE(prediction_id)`) and innings summaries (`UNIQUE(innings_id)`) stay in **PostgreSQL transactions**.
- **What Redis solves:** Cross-instance WebSocket fan-out ONLY (`MatchWebSocketHub` was previously process-local).

## 2. Files Created & Modified
- **Created:**
  - `backend/app/realtime/redis_bridge.py` (`PubSubTransport`, lazy-importing `AsyncRedisPubSubTransport`, `RedisEventBridge` with self-echo drop, bounded reconnect, non-secret `snapshot()`)
  - `docker-compose.multi.yml` (internal-only PG 16 + Redis 7, `backend-a` `:8001`, `backend-b` `:8002`)
  - `backend/tests/test_redis_bridge.py` (Scenarios A–F + 50-client two-instance benchmark)
  - `docs/modules/module-22.md`
- **Modified:**
  - `backend/app/realtime/hub.py` (`broadcast_local`, `broadcast`, `set_event_bridge`)
  - `backend/app/core/config.py` (`redis_enabled`, `redis_url`, `redis_channel_prefix`, `redis_connect_timeout_seconds`, `instance_id` + fail-fast validation)
  - `backend/app/main.py` (optional bridge lifecycle, `/api/health/ready` `"redis"` field, `/api/metrics` `"redis"` snapshot)
  - `backend/tests/test_observability.py` (updated readiness dict assertion with `"redis": "disabled"`)
  - `.env.example`, `PROGRESS.md`, `CHANGELOG.md`, `REQUIREMENTS_TRACEABILITY.md`, `docs/modules/module-21.md`
- **Untouched:** `docker-compose.yml`, `docker-compose.prod.yml`, `backend/requirements.txt` (Redis client is cleanly lazy-imported when `REDIS_ENABLED=true`).

## 3. Verification Results (Honest Status Breakdown)
| Check | Status | Exact Result |
|---|---|---|
| `ruff check` (M22 files) | **PASS** | `All checks passed!` |
| `pytest tests/test_redis_bridge.py` (in-process 2-instance `MatchWebSocketHub` + broker) | **PASS** | **3/3 passed** (config guardrails, Scenarios A–F, 50-client 2-instance bench) |
| 50-client 2-instance comparative bench (`25` on A + `25` on B) | **PASS** | `1,000/1,000` ok, P50 **`1.337 ms`**, P95 **`3.352 ms`**, P99 **`6.455 ms`**, MAX **`6.804 ms`** (in-process) |
| `docker compose -f docker-compose.multi.yml config --quiet` | **PASS** | `MULTI_COMPOSE_VALID` |
| `docker compose -f docker-compose.yml config --quiet` | **PASS** | `DEV_COMPOSE_VALID` |
| Backend full non-PG `pytest -q` | **PASS** | Verified after updating `test_observability.py` assertion (`54 passed, 45 skipped`) |
| Frontend `typecheck` + `vitest --run` | **PASS** | `0` errors; **6/6 files, 42/42 tests passed** |
| Live Redis 7 + 2-container Docker integration | **BLOCKED** | Docker Desktop daemon not running (`dockerDesktopLinuxEngine` unavailable) |

## 4. Failure & Recovery Guarantees
- **Redis outage / disconnect:** `bridge.degraded` flips to `True`, `/api/health/ready` reports `"redis": "degraded"` while keeping PostgreSQL readiness `200`, local clients on the leader instance continue receiving balls, and the subscriber retries with bounded exponential backoff.
- **Self-echo suppression:** Messages published with `origin == self.instance_id` are dropped before `broadcast_local()`.
- **Duplicate publication:** `MatchWebSocketHub` deduplicates ball events by monotonic `seq`.
- **Single-instance default:** `REDIS_ENABLED=false` preserves 100% existing M00–M21 behavior with zero Redis dependency.

## 5. Limitations & Next Steps
- Live multi-container Redis 7 testing requires starting Docker Desktop and installing optional `redis>=5.2,<6` in the backend image.
- Redis Pub/Sub is intentionally ephemeral (not durable); PostgreSQL + `ws_outbox` + `since=<lastSeq>` remain the recovery authority.
