# Module 05 — Always-Live `demo` Simulator & Restart Recovery

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 21, 2026  

## 1. Objective
Connect the pure deterministic cricket engine (M04) to PostgreSQL 16 (M02) through a single authoritative transactional write service, concurrency-safe seeding, fixed 64-bit advisory-lock simulator leadership, monotonic 2.5s cadence, bounded restart recovery, and admin-only `POST /api/matches/{id}/simulate`.

## 2. Files Created / Updated
- Backend: `app/core/config.py`, `app/db/session.py`, `app/services/match_seed.py`, `app/services/match_service.py`, `app/services/simulator.py`, `app/api/matches.py`, `app/main.py`
- Tests: `tests/test_simulator.py`
- Infra / Docs: `.env.example`, `docker-compose.yml`, `ARCHITECTURE.md`, `API_CONTRACT.md`, `SECURITY.md`, `REQUIREMENTS_TRACEABILITY.md`, `PROGRESS.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/modules/module-04.md`, `docs/modules/module-05.md`

## 3. Core Invariants & Architecture
- **Demo match:** Original fictional teams **Deccan Strikers** (`DCS`) vs **Coastal Falcons** (`CSF`), 11 fictional players per team identified by `(team_id, batting_order)`, default **6 overs/innings** (`DEMO_OVERS_PER_INNINGS` configurable).
- **`matches.next_seq` semantics:** Unambiguously **"next sequence to allocate"**, initialized strictly to **`1`**. Allocates `seq = match.next_seq` and increments `match.next_seq = seq + 1` in the same transaction. Never resets across innings, cycles, or restarts.
- **Transaction boundary (`advance_match_delivery`):** Locks `matches` → active `match_cycles` → active `innings` via `SELECT ... FOR UPDATE`; verifies hierarchy; reconstructs active innings; derives/restores RNG from committed DB state; applies M04 rules; writes `deliveries`, updates `innings`, upserts `over_summaries`, writes 1 factual `ai_commentary` (`source='template'`), executes innings/cycle transition when complete (`target = inn1 + 1`; win/loss/tie result; new distinct derived cycle seed), and writes `ws_outbox` (`idempotency_key = f"ball:{match_id}:{seq}"`) — **zero direct WS publishing inside the transaction**.
- **RNG rollback safety:** Generator state is reconstructed strictly inside each transaction from the last committed `rng_state` (or `derive_innings_seed(cycle.seed, innings_no)`). Failed/rolled-back transactions never leak advanced RNG state.
- **Advisory-lock leadership:** Fixed 64-bit key **`202612210005`** held on a dedicated `AUTOCOMMIT` physical PostgreSQL connection for the simulator's entire leadership lifetime. Connection pool sized (`pool_size=8`, `max_overflow=8`). Non-leaders remain healthy and retry every `5s`.
- **Query / reconstruction complexity:** `O(balls in active innings)` (`WHERE innings_id = :id ORDER BY delivery_index ASC`), independent of total historical deliveries across cycles.
- **Maintenance safety:** Set `SIMULATOR_ENABLED=false` during migrations/maintenance. Never run `alembic downgrade` against live demo history.

## 4. Exact Verification Results
- **`ruff check app tests alembic/env.py`:** `All checks passed!`
- **`pytest -v` (full live PG 16 suite):** **`35 passed, 0 skipped, 1 Starlette deprecation warning` in `10.07s`**
  - All 8 new simulator tests passed (idempotent/concurrent seed, atomic delivery/outbox/commentary + rollback leaves zero rows & unchanged `next_seq`, over summary with wides/no-balls, innings 1→2 target=inn1+1, tie + cycle rollover + distinct cycle seeds + monotonic `seq`, all-out & target chase, restart recovery identical on fresh engine/session, mismatched hierarchy rejected, advisory lock blocks 2nd leader + release/reacquire + survives transient tick error, admin `/simulate` `401`/`403`/`404`/`200` + 6 concurrent calls serialized `1..6`).
- **Live Docker stack (`krikbuzz-postgres` + `krikbuzz-backend`, `SIMULATOR_ENABLED=true`):**
  - Advisory lock verified in `pg_locks`: `lock_key = 202612210005`, `granted = t`.
  - Integrity counts after 10 live ticks: `next_seq = 11`, `deliveries = 10`, `outbox = 10`, `template_commentary = 10`.
  - **Actual committed delivery timestamps & intervals (`demo`):**
    - `seq 1→2`: `2.497s` | `seq 2→3`: `2.500s` | `seq 3→4`: `2.501s` | `seq 4→5`: `2.500s`
    - `seq 5→6`: `2.499s` | `seq 6→7`: `2.498s` | `seq 7→8`: `2.500s` | `seq 8→9`: `2.496s` | `seq 9→10`: `2.499s`
    - **Min:** `2.496s` | **Avg:** `2.499s` | **Max:** **`2.501s`** (zero drift, well within 3.0s!).
  - Live HTTP RBAC smoke test on `POST /api/matches/demo/simulate`: no token → `401`, fan token → `403`. *(Note: `404` & `200` covered by `test_admin_simulate_rbac_and_concurrency` without leaving any admin user in dev DB.)*
- **Note caught during live check:** PowerShell `$env:APP_ENV="test"` and `$env:SIMULATOR_ENABLED="false"` leaked into `docker compose up` once during initial rebuild; caught immediately via container logs, recreated cleanly with `APP_ENV=development` and `SIMULATOR_ENABLED=true`.

## 5. Final Verification Addendum (Live Transitions, Outbox Schema, Atomicity & Env)
- **Live transition cadence (`demo`, natural run, zero `/simulate` calls, 84 deliveries / 83 intervals):**
  - Cycle 1 result: `Coastal Falcons won by 9 wicket(s)` (`52/3` in 36 legal balls vs `53/1` in 35 legal balls, target `53`).
  - **Innings 1 → Innings 2 (`seq 39 → 40`):** `2026-12-21 07:50:17.650912+00` → `07:50:20.150577+00` = **`2.500s`**
  - **Cycle 1 → Cycle 2 (`seq 74 → 75`, wide with `ball_in_over=NULL`):** `2026-12-21 07:51:45.137619+00` → `07:51:47.637855+00` = **`2.500s`**
  - **Cycle 2 normal ball (`seq 75 → 76`, `ball_in_over=1`):** `2.500s`
  - **Full sample (`seq 1..84`):** `min_seq=1`, `max_seq=84`, `next_seq=85`, `min=2.494s`, **`avg=2.500s`**, **`max=2.504s`** (zero avoidable gaps > `3.0s`).
  - **Post-transition counts:** `active_cycles=1`, `active_innings=1`.
- **Actual `ws_outbox` schema provenance:** `idempotency_key VARCHAR(160) NOT NULL` (`uq_ws_outbox_idempotency_key`) AND `uq_ws_outbox_ball_match_seq` **already existed in initial M02 migration `3c4b262ba623_initial_schema.py` (line 141)**, `app/db/models.py`, and `DATABASE_DESIGN.md` — no undocumented schema change was made in M05.
- **One-delivery atomicity (`seq=37`):** `deliveries=1`, `ws_outbox=1`, `ai_commentary=1`; `same_delivery_id=t`, `idempotency_key='ball:demo:37'`, `payload.type='ball'`, `payload.seq=37`, `post_runs=sb_runs=52`, `post_wickets=sb_wickets=2`, `post_legal_balls=sb_legal=34`, `source='template'`, `model=NULL`, text `'5.4: 1 run(s), Kabir Malhotra off Yashwant Pawar.'`.
- **Container env verified (non-secret flags):** `APP_ENV=development`, `LOG_LEVEL=INFO`, `SIMULATOR_ENABLED=true`, `SIMULATOR_INTERVAL_SECONDS=2.5`, `DEMO_OVERS_PER_INNINGS=6`, `DEMO_SEED=20261221`, `DB_CHECK_ON_STARTUP=true`.
- **Safe PowerShell Docker rebuild procedure (prevents test env leakage):**
  ```powershell
  Remove-Item Env:APP_ENV, Env:SIMULATOR_ENABLED, Env:DB_CHECK_ON_STARTUP, Env:DATABASE_URL -ErrorAction SilentlyContinue
  docker compose up -d --build backend
  ```
  (Or run pytest inside a fresh PowerShell subshell `powershell -Command { ... }` so env vars never persist in the parent shell.)
