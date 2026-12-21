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
