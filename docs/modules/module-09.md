# Module 09 — Persistent Fan Chat & Rate Limiting

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 22, 2026  

## 1. Objective & Scope Boundary
Implement persistent, match-scoped, PostgreSQL rate-limited (`5` messages / `10s` per user per match) fan chat with plain-text XSS safety, transactional outbox publishing, and a dedicated WebSocket chat lane that never alters ball head-of-line order or `last_sent_seq`. AI abuse moderation (`HTTP 422` / `503`) is explicitly deferred to **M10**.

## 2. Database Schema Changes
- **None (zero Alembic migration required).** Reused the existing M02 `chat_messages` and `ws_outbox` tables verbatim after inspecting `\d chat_messages` in live PostgreSQL 16.
- M09 sets `moderation_status='pending'` and `moderation_reason='m09_unmoderated_deferred_to_m10'` through a clean `ModerationHook` seam so the M02 CHECK constraint is satisfied honestly without pretending AI moderation ran.

## 3. Files Created & Modified
- **Created:** `backend/app/schemas/chat.py`, `backend/app/services/chat.py`, `backend/app/api/chat.py`, `backend/tests/test_chat.py`, `docs/modules/module-09.md`
- **Modified:** `backend/app/realtime/outbox_dispatcher.py`, `backend/app/main.py`, `API_CONTRACT.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `SECURITY.md`, `REQUIREMENTS_TRACEABILITY.md`, `PROGRESS.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/modules/module-08.md`
- **`.env.example`:** Unchanged (no new environment variables required).

## 4. API Endpoints & Payloads
- **`POST /api/matches/{match_id}/chat`** — Bearer auth required (`401` + `WWW-Authenticate: Bearer`), `extra="forbid"`, trims whitespace (`1..500`), rejects `\x00` and invalid `Cc` control chars (allows `\n`, `\t`, Unicode/emoji). Returns **`201`**, `404` unknown match, `422` invalid, `429` rate limited (`Retry-After`).
- **`GET /api/matches/{match_id}/chat?limit=50`** — Public (`1..200`, default `50`, `Cache-Control: no-store`). Fetches latest `limit` non-rejected messages `DESC` and reverses to ascending chronological order. Never leaks `email`, `password_hash`, tokens, or `moderation_reason`.
- **WS Event:**
```json
{
  "type": "chat",
  "message": {
    "id": "...",
    "matchId": "demo",
    "userId": "...",
    "name": "M09 Smoke Fan",
    "text": "What a crack!",
    "createdAt": "2026-12-24T07:14:42.000000+00:00"
  }
}
```

## 5. Rate Limiting & Transaction Boundary
- **Mandatory rule:** `5` messages per `10s` rolling window per `(match_id, user_id)`.
- **Serialization:** Deterministic signed 64-bit `pg_advisory_xact_lock` derived via BLAKE2b(`krikbuzz:chat_rl:{match_id}:{user_id}`). Automatically released on `COMMIT`/`ROLLBACK`; works across concurrent transactions, restarts, and multiple backend processes without Redis.
- **Window & `Retry-After`:** Uses PostgreSQL server time (`SELECT now()`) minus `timedelta(seconds=10)`. When `>= 5` messages exist in the window, computes `max(1, math.ceil(10 - (db_now - oldest).total_seconds()))` for `Retry-After`.
- **Atomic transaction:** Match check → advisory lock → sliding-window check → moderation seam → `INSERT chat_messages` → `INSERT ws_outbox(event_type='chat', seq=NULL, idempotency_key='chat:{msg.id}')` → `COMMIT` → post-commit `dispatcher.notify()`.

## 6. Outbox & WebSocket Delivery
- `BallOutboxDispatcher` executes three strictly separated lanes per match (never combining nullable `seq` with `seq NULLS LAST`):
  - **Phase 1 (Ball):** `event_type='ball'` strict ascending `seq` head-of-line.
  - **Phase 2 (Causal settlement):** `prediction_settled` / `leaderboard` held until causing `ball.seq <= row.seq` is published.
  - **Phase 3 (Chat):** `event_type='chat'` in strict `id ASC` insertion order; poison/retrying chat rows halt **only** the chat lane.
- `MatchWebSocketHub` never updates `ClientSession.last_sent_seq` or runs ball seq deduplication on `type == "chat"`. Slow consumers (`1013`) never block healthy clients.

## 7. Exact Verification Results & Actual Measurements
- **`ruff check app tests alembic/env.py`:** `All checks passed!`
- **`pytest -v` (full live PostgreSQL 16 suite):** **`55 passed, 0 skipped, 1 Starlette deprecation warning` in `34.58s`**
  - `test_chat_schema_validation_pure` PASSED
  - `test_api_validation_security_history_and_query_count` (`<= 3` queries, no N+1, XSS plain text, `pending` deferral status, rejected hidden) PASSED
  - `test_rate_limit_window_isolation_restart_and_concurrency` (5x201, 6th 429 + `Retry-After`, user/match independence, restart persistence, window expiry reopen, 10-thread barrier `5x201 + 5x429`) PASSED
  - `test_transaction_rollback_and_poison_isolation` (hook failure leaves 0 rows; poison chat increments `poison_events` without blocking ball `seq=1`) PASSED
  - `test_ws_chat_mixed_order_multiclient_and_slow_isolation` (exact live order `ball(1..5) → chat → ball(6) → prediction_settled → leaderboard`, `last_sent_seq == 6` untouched by chat, slow client `slow_close=True`) PASSED
- **Live Docker Rebuild (`APP_ENV=development`, `SIMULATOR_ENABLED=true`, `OUTBOX_ENABLED=true`, `OUTBOX_MATCH_ID=demo`):**
  - `krikbuzz-backend`: healthy in **`5s`**, **`67.71 MiB`** RAM (`1.80%`)
  - `krikbuzz-postgres`: **`62.97 MiB`** RAM (`1.68%`)
  - `/api/health/realtime`: `unpublishedBallBacklog: 0`, `poisonEvents: 0`, `outboxIsLeader: true`, `simulatorIsLeader: true`
- **Live HTTP + WebSocket Smoke Test (`demo`, cleaned up afterward):**
  - `GET /api/matches/demo/chat` (empty): `200` (`69.1 ms` cold)
  - Unauthenticated `POST /api/matches/demo/chat`: `401` (`WWW-Authenticate: Bearer`)
  - 6th message within 10s: **`429 Retry-After=10`**
  - `CHAT_POST_LATENCY_MS`: `min=19.1`, `avg=27.5`, `max=32.2 ms`
  - `CHAT_WS_BROADCAST_LAG_MS`: `min=18.3`, `avg=72.7`, `max=133.2 ms`
  - `CHAT_HISTORY_PASS`: `200` (`10.5 ms`), `count=5`, ascending, `<script>` stored verbatim as plain text, zero email leak
  - `LIVE_MIXED_ORDER_PASS`: `balls=1748..1758` (`11` balls), `5` chats, `ball(15, seq=1758) < settled(16) < leaderboard(17)`
  - `RATE_LIMIT_EXPLAIN`: Planning `0.357 ms`, Execution `0.385 ms` (`Seq Scan` on 5 rows; `ix_chat_messages_match_created` covers large history)

## 8. Known Limitations
- **AI moderation is NOT implemented yet** — messages persist as `pending` (`m09_unmoderated_deferred_to_m10`). M10 adds fail-closed moderation before persistence/broadcast (`422` abusive, `503` outage).
- **At-least-once WS delivery:** If broadcast succeeds but `published_at` update fails, a retry may resend the same chat `message.id`; frontend M16 should deduplicate by `message.id`.
- Frontend chat UI is deferred to M16; public hosting remains unprovisioned pending explicit approval.
- One harmless `starlette.testclient` `anyio.abc.BlockingPortal` deprecation warning remains in pytest.
