# Module 08 — Predictions and Live Leaderboard

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 22, 2026  

## 1. Objective
Implement authenticated over-runs bucket predictions (`0-5`, `6-10`, `11+`), deadlock-free submission locking, transactional idempotent settlement (`10`/`3`/`0` points), incomplete/future prediction voiding, public leaderboard with deterministic tie-breaking, user-scoped `predictions/me`, and causal WebSocket `prediction_settled` / `leaderboard` outbox dispatch without altering ball head-of-line ordering.

## 2. Endpoints Implemented
- `POST /api/matches/{match_id}/predictions` — Bearer auth required (`401` + `WWW-Authenticate: Bearer`), returns **`201`**. Accepts `innings` (`1|2`), `over` (`1..overs_per_innings`), `bucket` (`"0-5"|"6-10"|"11+"`), optional `cycle` (`>= 1`). Unknown fields rejected (`extra="forbid"`, `422`); unknown match `404`; stale cycle, non-active innings, started over, or duplicate `409`.
- `GET /api/matches/{match_id}/leaderboard` — Public. Returns settled-only entries with `rankingMode: "sequential_tiebreak"`, `rank`, `userId`, `name`, `totalPoints`, `exactHits`, `adjacentHits`, `settledCount`, `cyclePoints`, and `lastSettledAt` (no email or private fields).
- `GET /api/matches/{match_id}/predictions/me` — Bearer auth required. Returns only the authenticated user's predictions for the match with settlement details when settled.

## 3. Global Lock Order & Concurrency Safety
Both `submit_prediction` and `advance_match_delivery` acquire row locks in the **exact same global order**:
1. `matches` (`SELECT ... FOR UPDATE`)
2. `match_cycles` (`status='active'`, `SELECT ... FOR UPDATE`)
3. `innings` (`status='in_progress'`, `SELECT ... FOR UPDATE`)

Over locking checks both `deliveries` and `over_summaries` inside the locked transaction, so **even an illegal first delivery (wide or no-ball)** locks the over immediately. Concurrent duplicates catch PostgreSQL `IntegrityError` (`UNIQUE(user_id, innings_id, over_no)`), roll back cleanly, and return `409`.

## 4. Transactional Settlement & Voiding Rules
- **Settlement (`settle_completed_over_in_tx`):** Triggered inside `advance_match_delivery` on the 6th legal delivery (`outcome.over_completed`). Totals all runs in the over (batter runs, wides, no-balls, byes, leg-byes).
  - Exact bucket: **10 pts**
  - Adjacent bucket (`0-5` ↔ `6-10` ↔ `11+`): **3 pts**
  - Non-adjacent (`0-5` vs `11+`): **0 pts**
- **Idempotency:** Uses `INSERT ... ON CONFLICT (prediction_id) DO NOTHING RETURNING id` (`prediction_settlements.prediction_id` is `UNIQUE`). Never relies on `result.rowcount` (which returns `-1` under SQLAlchemy 2.0 + `psycopg` with `ON CONFLICT DO NOTHING`).
- **Voiding (`void_remaining_predictions_in_tx`):** On `outcome.innings_completed` (all-out, target chase, or overs complete), **settles a completed 6th-ball over first**, then marks all remaining pending predictions (partial current over and undelivered future overs) as `status='void'` with **zero** settlement rows and zero fabricated points.
- **Leaderboard tie-break (`sequential_tiebreak`):** `total_points DESC`, `exact_hits DESC`, `last_settled_at ASC`, `user_id ASC`.

## 5. Causal Non-Ball WebSocket Outbox Dispatch
- `settle_completed_over_in_tx` writes `prediction_settled` (`idempotency_key="prediction_settled:{innings_id}:{over_no}"`) and a single public `leaderboard` snapshot (`idempotency_key="leaderboard:{innings_id}:{over_no}"`) with `seq = triggering_seq` inside the settlement transaction.
- `BallOutboxDispatcher` runs two phases per match:
  - **Phase 1 (Ball lane):** Strict ascending `seq` head-of-line; never leapfrogs pending retries or poison rows.
  - **Phase 2 (Causal non-ball lane):** Dispatches `prediction_settled` and `leaderboard` only when `min_unpublished_ball_seq` is `None` or `> row.seq`.
  - Ready checks compare `next_retry_at <= func.now()` (PostgreSQL server time) to avoid host/container clock skew.
- `MatchWebSocketHub` tracks `ClientSession.last_sent_seq` and applies seq deduplication **strictly** to `type == "ball"`.
- `docker-compose.yml` sets `OUTBOX_MATCH_ID=demo` so the live container never steals isolated test-match outbox rows during local pytest runs.

## 6. Files Created / Modified
- **Created:** `backend/app/schemas/predictions.py`, `backend/app/services/predictions.py`, `backend/app/api/predictions.py`, `backend/tests/test_predictions.py`, `DEPLOYMENT.md`, `docs/modules/module-08.md`
- **Modified:** `backend/app/services/match_service.py`, `backend/app/realtime/outbox_dispatcher.py`, `backend/app/core/config.py`, `backend/app/main.py`, `backend/tests/test_websocket_hub.py`, `docker-compose.yml`, `.env.example`, `API_CONTRACT.md`, `ARCHITECTURE.md`, `SECURITY.md`, `REQUIREMENTS_TRACEABILITY.md`, `PROGRESS.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/modules/module-07.md`

## 7. Exact Verification Results
- **`ruff check app tests alembic/env.py`:** `All checks passed!`
- **`pytest -v` (full live PostgreSQL 16 suite):** **`50 passed, 0 skipped, 1 Starlette deprecation warning` in `43.40s`**
  - `test_bucket_scoring_matrix_pure` PASSED
  - `test_validation_auth_cycle_locks_and_isolation` PASSED
  - `test_no_ball_lock_settlement_idempotency_tiebreak_and_ws_order` PASSED
  - `test_voiding_incomplete_over_and_sixth_ball_all_out_and_rollback` PASSED
  - `test_concurrent_duplicate_and_submit_vs_first_ball_race` PASSED
  - `test_target_chase_incomplete_and_sixth_ball_and_tiebreak` PASSED
- **Live Docker Rebuild (`APP_ENV=development`, `SIMULATOR_ENABLED=true`, `OUTBOX_ENABLED=true`, `OUTBOX_MATCH_ID=demo`):**
  - `krikbuzz-backend` healthy after `5s`, `unpublishedBallBacklog: 0`, `poisonEvents: 0`, `outboxIsLeader: true`, `simulatorIsLeader: true`.
- **Live Docker M08 End-to-End Smoke + Causal WebSocket Test (`demo`, temp user cleaned up afterward):**
  - `GET /api/matches/demo/leaderboard` → `200` (`entries: []`)
  - Unauthenticated `POST /api/matches/demo/predictions` → `401` (`WWW-Authenticate: Bearer`)
  - Authenticated prediction (`cycle=21, innings=2, over=2, bucket="6-10"`) → `201`
  - Over 2 finished on `seq=1520` (`actualRuns=2, actualBucket="0-5", points=3, adjacentHits=1`)
  - WebSocket causal order verified: `ball(idx=7, seq=1520) < prediction_settled(idx=8) < leaderboard(idx=9)`
  - `GET /api/matches/demo/predictions/me` → `200` (`status: "settled", points: 3`)
  - `GET /api/matches/demo/leaderboard` → `200` (no `email` leaked)
  - Smoke user rows deleted (`prediction_settlements` → `predictions` → `users`); zero `demo` deliveries removed.
- **Measured Docker Container Memory:**
  - `krikbuzz-backend`: **`69.67 MiB`** (`69.27 MiB` pre-rebuild)
  - `krikbuzz-postgres`: **`60.56 MiB`** (`60.7 MiB` pre-rebuild)
  - Fly.io Managed Postgres Developer (20-conn limit): proposed prod pool `DB_POOL_SIZE=6`, `DB_MAX_OVERFLOW=6` + 2 advisory locks = **14 max < 20** (6 headroom). Keeping **512 MB** (`\$3.69/mo`) VM recommendation pending M10–M13/M21 re-measurement.

## 8. Sample Live Leaderboard Payload
```json
{
  "matchId": "demo",
  "rankingMode": "sequential_tiebreak",
  "entries": [
    {
      "rank": 1,
      "userId": "86cf8810-6e84-4fc3-ab92-26e41d8c3e10",
      "name": "M08 Smoke Fan",
      "totalPoints": 3,
      "exactHits": 0,
      "adjacentHits": 1,
      "settledCount": 1,
      "cyclePoints": { "21": 3 },
      "lastSettledAt": "2026-12-24T07:05:07.033947+00:00"
    }
  ]
}
```

## 9. Known Limitations
- Legacy clients omitting `cycle` silently target the currently active cycle; the first-party frontend (M16) must always send `cycle`.
- `leaderboard` recomputes in-memory from settled predictions for the match; fine for competition scale, optimize with materialized aggregates if match history grows very large.
- Prediction/leaderboard UI is deferred to M16; public Fly.io provisioning awaits explicit approval.
- One harmless `starlette.testclient` `anyio.abc.BlockingPortal` deprecation warning remains in pytest.
