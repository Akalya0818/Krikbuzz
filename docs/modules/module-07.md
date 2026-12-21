# Module 07 — WebSocket Hub, Transactional Outbox Dispatcher & Race-Free Reconnection

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 22, 2026  

## 1. Objective
Implement `/ws?matchId=<id>&since=<seq>` with subscribe-before-replay, explicit `asyncio.Lock` state-machine handoff, bounded replay concurrency & direct chunk backpressure (>256 balls supported), single writer per client, slow-client isolation (`1013`), browser `Origin` validation (`1008`), idle `ping` heartbeats, and a single-leader PostgreSQL outbox dispatcher (`event_type="ball"` strictly head-of-line ascending `seq`).

## 2. Files Created / Updated
- Backend: `app/core/config.py`, `app/realtime/__init__.py`, `app/realtime/hub.py`, `app/realtime/outbox_dispatcher.py`, `app/api/ws.py`, `app/api/matches.py`, `app/services/simulator.py`, `app/main.py`
- Tests: `tests/test_websocket_hub.py`, `tests/load_test_ws.py`
- Infra & Docs: `.env.example`, `docker-compose.yml`, `ARCHITECTURE.md`, `API_CONTRACT.md`, `SECURITY.md`, `REQUIREMENTS_TRACEABILITY.md`, `PROGRESS.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/modules/module-07.md`

## 3. Exact Verification Results
- **`ruff check app tests alembic/env.py`:** `All checks passed!`
- **`pytest -v` (full live PG 16 suite):** **`44 passed, 0 skipped, 1 Starlette deprecation warning` in `26.82s`**
  - `test_ws_validation_and_origin_enforcement` PASSED
  - `test_prolonged_replay_over_256_and_live_race_handoff` (270 historical + 5 live during replay → `[1..275]`, zero disconnect) PASSED
  - `test_slow_client_isolated_without_delaying_healthy_client` (slow client delayed 2.0s/send isolated `1013`; healthy client got `[1..9]` in `<0.5s`) PASSED
  - `test_heartbeat_ping_does_not_disturb_ball_order` PASSED
  - `test_outbox_head_of_line_retry_recovery_and_poison_halt` (no wake fallback poll, head-of-line retry prevents leapfrogging, `published_at` failure recovery, poison row halts visibly & increments `poison_events`, advisory lock blocks 2nd leader) PASSED
- **Live Docker rebuild (`APP_ENV=development`, `SIMULATOR_ENABLED=true`, `OUTBOX_ENABLED=true`):**
  - Existing M05/M06 backlog drained cleanly in ascending `seq` order (`unpublishedBallBacklog: 0`, `poisonEvents: 0`, `outboxIsLeader: true`, `simulatorIsLeader: true`).
- **Real 50-Client Live Network WebSocket Load Test (`ws://localhost:8000/ws?matchId=demo&since=527`, measuring live seqs `[529..532]`):**
  - Connected clients: **`50`**
  - Expected / Received: **`200` / `200`**
  - Missing / Raw duplicates / Out-of-order: **`0` / `0` / `0`**
  - Latency **`P50`: `74.8 ms`** | **`P95`: `97.1 ms`** | **`P99`: `97.8 ms`** | **`MAX`: `97.9 ms`** (requirement `< 1,000 ms`)
  - Concurrent `/api/health` event-loop probe MAX: **`34.7 ms`**
  - Verdict: **`PASS`**
- **Real Restart & Reconnect Recovery Test:**
  - `lastSeq` before `docker compose restart backend`: `532` → back healthy in ~2s → reconnected with `since=532` → recovered **`[533, 534, 535]`** → **`PASS`**

## 4. Early Public Deployment Feasibility Assessment (No Resources Provisioned!)
- **Option 1 — Free (`$0.00` through Jan 31, 2027):** **Oracle Cloud Always Free Ampere A1 VM** (Docker Compose: FastAPI + PG 16 + Caddy auto-HTTPS/WSS) + static frontend on Cloudflare Pages/Vercel. *Pros:* `$0`, 200 GB persistent storage (holds full 2.18 GB / 42d history with zero ball deletion!), native WSS, true always-on. *Risk:* Frequent A1 "out of host capacity" in busy regions; card verification required; self-managed TLS/OS.
- **Option 2 — Lowest-Cost Reliable Paid (`~$10.60–$12.00` through Jan 31, 2027):** **Fly.io `shared-cpu-1x 512 MB` (`$3.69/mo`) + Managed Postgres Developer (`$4.00/mo`, auto-grows 1–5 GB, HA standby, daily backup)** + free static frontend. *Pros:* Zero-ops HTTPS/WSS, non-expiring persistent storage > 2.18 GB, always-on.
- **Disqualified for 42-day continuous intact replay:** Render Free (sleeps 15m, DB expires 30d), Railway Free (`$1` credit burns fast), Supabase Free (500 MB cap fills in ~10–12d without violating replay retention), Neon Free (100 CU-hr cap exceeded by 24/7 writes).

## 5. Known Limitations
- Multi-instance horizontal WS fan-out (Redis Pub/Sub) is intentionally deferred to bonus M22.
- Non-ball outbox dispatch (`chat`, `commentary`, `leaderboard`, `innings_summary`) will be enabled in their respective modules (M09–M13).
