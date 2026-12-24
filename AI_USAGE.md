# Krikbuzz Live — AI Usage Log

Honest log of where AI assistance is used during development, how outputs are verified, and which decisions the developer explicitly approved.

## Module 00 — Preflight, Feasibility & Architecture (2026-12-21)

- **AI Assistance Used:**
  - Read-only workspace & tooling inspection script generation (PowerShell).
  - Web research summarizing 2026 published hosting tiers (Fly.io, Render, Railway, Oracle Cloud) and LLM API rate limits/pricing (Google Gemini AI Studio, Groq).
  - Cost/throughput math modeling, Mermaid architecture diagram drafting, and baseline documentation authoring.
- **Verification Performed:**
  - Local tool versions verified directly via PowerShell execution (`git 2.54.0`, `python 3.13.9` / `3.14.2`, `node v24.14.1`, `docker 29.8.2`, Docker daemon stopped, 7.68 GB RAM, 293.01 GB free disk).
  - Initial 3.0s simulator math was caught in review and **corrected to 2.5s cadence** (`34,560 deliveries/day`, `1,451,520 deliveries/42d`, `5,760 6-ball batches/day`).
  - Storage check caught that 500 MB free DB tiers cannot retain 42 days of intact ball history (~2.18 GB) without violating replay guarantees.
  - All pricing/limit estimates are documented as estimates requiring live account-console verification prior to M07 hosting lock and M10 LLM lock.
- **User-Approved Decisions:**
  - Python 3.13 isolated venv, PostgreSQL 16 via Docker Compose, React/TS + FastAPI stack, env-based admin bootstrap, Redis deferred until mandatory core passes, free-first with no unapproved paid services, local-first development, strict `GREEN SIGNAL MODULE XX` workflow.

## Module 01 — Repository, Foundation, Docker & CI (2026-12-21)

- **AI Assistance Used:**
  - Monorepo scaffold authoring (`backend/`, `frontend/`, `docker-compose.yml`, `.github/workflows/ci.yml`).
  - Dependency pinning via `pip freeze`, config validation, structured JSON logging, and test authoring.
- **Verification Performed:**
  - Ran `ruff check app tests`, `pytest -v`, `npm run typecheck`, `npm test -- --run`, `npm run build`, bundle secret scan, and `docker compose config --quiet`.
  - Fixed real `tsc -b` error (`TS2580: Cannot find name 'process'`) in `frontend/vite.config.ts` using Vite `loadEnv`.
  - Discovered and honestly reported `BLOCKED` live PostgreSQL 16 Docker check: `wsl --status` confirms WSL2 is not installed on Windows 11 Home, so Docker Desktop cannot start.
- **Unblock & Corrective Pass (after user installed WSL2 & started Docker Desktop):**
  - Ran `docker compose up -d --build`, verified `krikbuzz-postgres` (`PostgreSQL 16.16`) healthy and `krikbuzz-backend` started strictly afterward (~5.4s later).
  - Ran live `test_live_postgresql_16_connectivity` (5/5 backend tests passed, 0 skipped), verified exact `GET /api/health` response, untracked `*.tsbuildinfo` files, added `*.tsbuildinfo` to `.gitignore`, and reran all frontend/backend/secret checks cleanly.

## Module 02 — PostgreSQL Schema, Constraints & Alembic Migrations (2026-12-21)

- **AI Assistance Used:**
  - Authored SQLAlchemy 2.0 typed declarative models (`models.py`), Alembic configuration/env, live constraint/concurrency tests, and `DATABASE_DESIGN.md`.
- **Verification Performed:**
  - Verified Alembic round-trip (`upgrade head` → `check` → `downgrade base` → `upgrade head`) on empty Docker PostgreSQL 16.16.
  - Caught & fixed savepoint rollback scope in `test_schema_constraints.py` (switched to `begin_nested()`) so expected `IntegrityError` assertions do not undo seeded fixture rows.
  - Formatted code and verified `ruff check`, 11/11 pytest tests (incl. two-connection concurrency tests), zero orphaned custom enum types, zero leftover test rows, and healthy Docker services.

## Module 03 — Authentication & Server-Side Roles (2026-12-21)

- **AI Assistance Used:**
  - Authored `core/security.py`, `schemas/auth.py`, `api/deps.py`, `api/auth.py`, `services/bootstrap.py`, `tests/test_auth.py`, and `SECURITY.md`.
- **Verification Performed:**
  - Switched FastAPI dependencies to `Annotated[T, Depends(...)]` to eliminate all 9 Ruff `B008` warnings.
  - Verified 17/17 pytest tests on live PostgreSQL 16, rebuilt Docker backend container, and ran HTTP smoke tests against `http://localhost:8000` with cleanup.

## Module 04 — Deterministic Cricket Scoring Engine (2026-12-21)

- **AI Assistance Used:**
  - Authored `app/cricket/rules.py`, `app/cricket/generator.py`, and `tests/test_cricket_engine.py` implementing the user-corrected scoring rules subset.
- **Verification Performed:**
  - Caught & fixed a test-only mid-over bowler swap in `test_wickets_caught_modern_rule_run_out_and_all_out` (engine validation worked as intended) and wrapped two long comments for Ruff `E501`.
  - Verified 10/10 cricket tests (incl. AST purity check, JSON RNG round-trip, 600-delivery multi-innings invariants), 27/27 full backend pytest suite, and identical repeat runs on `seed=20261221`.

## Module 05 — Always-Live Demo Simulator & Restart Recovery (2026-12-21)

- **AI Assistance Used:**
  - Authored `match_seed.py`, `match_service.py`, `simulator.py`, `api/matches.py`, and `tests/test_simulator.py`.
- **Verification Performed:**
  - Clarified M04 verification tuple (`delivery_index=123` = 120 legal + 3 illegal extras).
  - Caught & fixed `test_all_out_and_target_chase_explicit` using a 2-over match instead of 1-over so 10 wickets occur before `overs_complete`.
  - Verified live Docker rebuild with `SIMULATOR_ENABLED=true`, live admin RBAC smoke tests, and measured actual committed inter-delivery intervals.

## Module 06 — Match APIs & Persistent Sequence Replay (2026-12-21)

- **AI Assistance Used:**
  - Extracted canonical ball-event projector (`app/services/events.py`), authored `app/schemas/matches.py`, `app/services/match_queries.py`, expanded `app/api/matches.py`, and wrote `tests/test_match_apis.py`.
- **Verification Performed:**
  - Caught & corrected two test-side assumptions: (1) 3 singles (not 4) complete innings 1 in the 1-over scorecard test; (2) on small dev tables Postgres picks `Seq Scan`, so `test_replay_uses_match_seq_index_plan` disables seqscan inside a rolled-back tx to confirm `uq_deliveries_match_seq` usability.
  - Verified full backend suite in a clean PowerShell subshell so test env vars cannot leak into Docker Compose; ran live `EXPLAIN ANALYZE` and live smoke tests across all 3 endpoints.

## Module 07 — WebSocket Hub, Outbox Dispatcher & Race-Free Reconnection (2026-12-21)

- **AI Assistance Used:**
  - Authored `app/realtime/hub.py`, `app/realtime/outbox_dispatcher.py`, `app/api/ws.py`, `tests/test_websocket_hub.py`, and real async network `tests/load_test_ws.py`.
- **Verification Performed:**
  - Fixed two test-side issues: (1) wrapped `TestClient(app)` in a `with` context manager so lifespan initializes `app.state.ws_hub`; (2) added `await asyncio.sleep(0.01)` between broadcasts in the slow-client test so the healthy client's 4-slot queue isn't synchronously flooded in 0.01ms.
  - Verified 44/44 live PostgreSQL 16 pytest tests, rebuilt Docker with `OUTBOX_ENABLED=true`, confirmed backlog drained cleanly (`0` unpublished), ran real 50-client live TCP WS load test (`200/200`, max `97.9 ms`, 0 missing/dupes/out-of-order), and ran real Docker restart/reconnect test (`[533, 534, 535]`).

## Module 08 — Predictions & Live Leaderboard (2026-12-24)

- **AI Assistance Used:**
  - Authored `schemas/predictions.py`, `services/predictions.py`, `api/predictions.py`, `tests/test_predictions.py`, `DEPLOYMENT.md`, and updated `match_service.py`, `outbox_dispatcher.py`, `config.py`, `main.py`, and `docker-compose.yml`.
- **Real Bugs Caught & Fixed During Verification:**
  - Live Docker outbox dispatcher stole isolated pytest rows (`ws-test-*`/`pred-test-*`) → added `OUTBOX_MATCH_ID=demo` scoping in `docker-compose.yml`.
  - Host vs Docker container clock skew caused `next_retry_at` checks to skip ready rows → switched `outbox_dispatcher.py` to compare against PostgreSQL `func.now()`.
  - **Critical bug:** SQLAlchemy 2.0 + `psycopg` returns `result.rowcount == -1` for `pg_insert(...).on_conflict_do_nothing(...)` without `.returning(...)`, so `newly_settled` stayed `0` and `prediction_settled`/`leaderboard` outbox events were never inserted → switched `settle_completed_over_in_tx` to `.returning(PredictionSettlement.id)` with `scalar_one_or_none() is not None`.
  - Updated `HTTP_422_UNPROCESSABLE_ENTITY` to `HTTP_422_UNPROCESSABLE_CONTENT` and bumped `test_prolonged_replay_over_256` wait loop for Windows ~15ms timer granularity.
  - Fixed test expectation in `test_no_ball_lock_settlement_idempotency_tiebreak_and_ws_order` (`8` runs is bucket `"6-10"`, so adjusted over 1 to `5` runs `"0-5"` to test exact `10` / adjacent `3` / non-adjacent `0`).
- **Verification Performed:**
  - `ruff check app tests alembic/env.py` clean; full live PostgreSQL 16 suite **`50 passed, 1 warning`**; rebuilt `krikbuzz-backend` cleanly; measured Docker container memory (`69.67 MiB` backend, `60.56 MiB` Postgres); live causal WebSocket smoke test executed against `demo` with temp user cleanup.

## Module 09 — Persistent Fan Chat & Rate Limiting (2026-12-24)

- **AI Assistance Used:**
  - Authored `schemas/chat.py`, `services/chat.py`, `api/chat.py`, `tests/test_chat.py`, extended `outbox_dispatcher.py` with Phase 3 dedicated chat lane, and updated `main.py` plus documentation.
- **Issues Caught & Fixed During Verification:**
  - Subtracting SQLAlchemy `text("make_interval(...)")` directly from Python `datetime` `db_now` raised `TypeError` → replaced with `db_now - timedelta(seconds=rate_limit_window_seconds)` (still strictly anchored to PostgreSQL `func.now()`).
  - Test helper `_active_bowler` selected `batting_order ASC` instead of `DESC` → fixed to `DESC`.
  - Mixed-order WS test originally connected with `since=6` after balls 1..6 committed (hub correctly deduplicated `seq <= 6`); updated test to connect at `since=0, hwm=0` and commit in 3 stages so `ball(1..5) → chat → ball(6) → prediction_settled → leaderboard` is observed live end-to-end.
  - Wrapped `E501` lines and aligned `non_ping` index filter before assertions.
- **Verification Performed:**
  - Verified live `chat_messages` schema via `psql \d chat_messages` (zero migration needed).
  - `ruff check app tests alembic/env.py` clean; full live PostgreSQL 16 suite **`55 passed, 1 warning` in `34.58s`**.
  - Rebuilt `krikbuzz-backend` cleanly (`67.71 MiB`), ran live HTTP + WS mixed-event + `429` + `EXPLAIN ANALYZE` smoke test against `demo` with full cleanup.

## Module 10 — LLM Abstraction & AI Moderation (2026-12-24)

- **AI Assistance Used:**
  - Authored `app/ai/__init__.py`, `app/ai/provider.py`, `app/ai/moderation.py`, `tests/test_ai_moderation.py`, `tests/benchmark_llm_moderation.py`, and upgraded `services/chat.py` to two short DB transactions around the LLM HTTP call.
- **Issues Caught & Fixed During Verification:**
  - Ruff `UP046`/`UP047` flagged old `Generic[TModel]` syntax → upgraded to Python 3.13 PEP 695 generic syntax.
  - `test_chat.py::test_transaction_rollback_and_poison_isolation` expected raw `"simulated failure"` string → updated to expect fail-closed `ChatModerationUnavailableError` (proving unexpected hook failures fail closed).
- **Honest Live Benchmark Status:**
  - Neither `GROQ_API_KEY` nor `GEMINI_API_KEY` was present locally; live provider benchmark is **PENDING** and clearly separated from `httpx.MockTransport` and `FakeLLMProvider` tests. Zero benchmark metrics were fabricated.
- **Verification Performed:**
  - `ruff check app tests alembic/env.py` clean; full live PostgreSQL 16 suite **`60 passed, 1 warning` in `32.71s`**.
  - Rebuilt `krikbuzz-backend` cleanly (`71.76 MiB`), verified live fail-closed HTTP `503` (0 rows written, 0 unmoderated chat broadcast, live ball `seq=1947` unaffected).

## Module 11 — AI Live Commentary (2026-12-24)

- **AI Assistance Used:**
  - Authored `app/ai/commentary.py`, `app/schemas/commentary.py`, `app/services/commentary.py`, `app/api/commentary.py`, `tests/test_ai_commentary.py`, added Phase 4 commentary lane to `outbox_dispatcher.py`, and wired optional `CommentaryWorker` into `main.py` & `config.py`.
- **Issues Caught & Fixed During Verification:**
  - Fixed helper typo `_runs_batter_is_six` in `app/ai/commentary.py`.
  - Fixed wicket test fixture in `test_ai_commentary.py` to supply `dismissed_player_id` (M04 cricket engine caught missing field immediately).
  - Wrapped one `E501` line in `tests/test_ai_commentary.py`.
- **Verification Performed:**
  - Inspected live `ai_commentary` and `ai_jobs` tables (zero Alembic migration needed).
  - `ruff check app tests alembic/env.py` clean; full live PostgreSQL 16 suite **`64 passed, 1 warning` in `33.16s`**.
  - Rebuilt `krikbuzz-backend` cleanly (`71.93 MiB`), ran live `GET /api/matches/demo/commentary` (`12.6 ms`, honest `source="template"`) and WS live ball cadence check (`2.484s` inter-ball gap).

## Module 12 — Grounded Ask the Match (2026-12-24)

- **AI Assistance Used:**
  - Authored `app/schemas/ask.py`, `app/ai/ask.py`, `app/services/ask.py`, `app/api/ask.py`, `tests/test_ask.py`, and mounted `ask_router` in `main.py`.
- **Real Bugs Caught & Fixed During Verification:**
  - Inspected `match_queries.py` and switched `services/ask.py` to reuse `state.batter_stats` / `state.bowler_stats` (`strike_rate`, `overs`) rather than recomputing them.
  - Caught bowler-repeat violation in `test_ask.py` (selected second bowler for over 2).
  - **Real validator bug:** `_OVER_RE` flagged `"required run rate 6.0"` as `invalid_over:6.0` → updated `validate_ask_answer` to allow verified decimal values in `valid_nums` when appearing in rate context (`rate`/`rrr`/`sr`/`rpo`/`per over`), while still strictly blocking invalid overs like `4.5 overs`.
- **Verification Performed:**
  - `ruff check app tests alembic/env.py` clean; full live PostgreSQL 16 suite **`67 passed, 1 warning` in `35.03s`**.
  - Rebuilt `krikbuzz-backend` cleanly (`70.41 MiB`), verified live `404`/`422`/fail-closed `503` (`14.6 ms`), and measured live `demo` evidence packet (`74.0 ms`, `10` queries, `1,084` bytes).

## Module 13 — AI Innings Summary (2026-12-24)

- **AI Assistance Used:**
  - Authored `app/schemas/summaries.py`, `app/ai/summaries.py`, `app/services/summaries.py`, `app/api/summaries.py`, `tests/test_summaries.py`, and mounted `summaries_router` in `main.py`.
- **Issues Caught & Fixed During Verification:**
  - Fixed import ordering (`I001`) in `app/api/summaries.py`.
  - In `test_summaries.py`: added over-5 runs to the pure test fixture so the grounding validator accepts `"Over 5 yielded 16 runs"`; switched over-2 ball-1 dismissal to `bts[1]` (after end-of-over swap); used active striker lookup for the 10-wicket all-out sequence; replaced hardcoded over-1 runs in `good_responder` after our grounding validator caught `unsupported_stat:18` on innings 2!
- **Verification Performed:**
  - Inspected live `innings_summaries` table via `psql \d` (zero Alembic migration needed).
  - `ruff check app tests alembic/env.py` clean; full live PostgreSQL 16 suite **`70 passed, 1 warning` in `39.97s`**.
  - Rebuilt `krikbuzz-backend` cleanly (`70.14 MiB`), verified live `demo` cycle `35` evidence (`118.3 ms`, `10` queries, `4,522` bytes), fallback `POST` (`63.1 ms`, `source="template"`), cached `POST` (`39.0 ms`, `cached=true`), and `GET` (`52.1 ms`).
