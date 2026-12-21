# Module 04 — Deterministic Cricket Scoring Engine

**Status:** `APPROVED`  
**Target Date:** Dec 21, 2026  

## 1. Objective
Implement a pure, deeply immutable, side-effect-free Python cricket scoring engine covering the **documented rules subset** required for the Krikbuzz Live simulated match centre (not claimed as complete MCC Cricket Law coverage).

## 2. Files Created / Updated
- `backend/app/cricket/__init__.py`
- `backend/app/cricket/rules.py`
- `backend/app/cricket/generator.py`
- `backend/tests/test_cricket_engine.py`
- Docs: `PROGRESS.md`, `REQUIREMENTS_TRACEABILITY.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/modules/module-04.md`

## 3. Supported Scoring Rules Subset
- **Zero coupling:** Verified via AST import test — no FastAPI, SQLAlchemy, psycopg, Alembic, HTTP, or LLM imports; no global mutable state.
- **Deep immutability:** All dataclasses (`BatterStats`, `BowlerStats`, `InningsState`, `DeliveryEvent`, `BallOutcome`) use `frozen=True, slots=True` and tuples exclusively. `apply_delivery` returns a brand-new state without mutating the input.
- **Normal legal ball:** `is_legal=True`, `balls_faced+1`, batter/team/bowler runs updated, boundaries `4`/`6` tracked (`completed_running_runs=0`).
- **Wide:** `is_legal=False`, `ball_in_over=None`, `balls_faced+0`, bowler charged all `wides` runs, automatic 1-run wide penalty never rotates strike (`completed_running_runs = wides - 1`).
- **No-ball:** `is_legal=False`, `ball_in_over=None`, **`balls_faced+0`**, batter runs credited to batter, bowler charged `1 + runs_batter`, automatic 1-run penalty never rotates strike.
- **Bye / Leg-bye:** `is_legal=True`, `balls_faced+1`, team total updated, **not** credited to batter runs or charged to bowler, strike rotates on physically completed runs.
- **Strike rotation:** Uses `completed_running_runs % 2` (never `total_runs % 2`), plus end-of-over swap after every 6th legal delivery (odd run on 6th legal ball double-swaps so striker retains strike).
- **Ball numbering:** `over_no = (pre_legal_deliveries // 6) + 1`, `ball_in_over = 1..6` for legal balls and `None` for illegal balls (associated with `over_no` and ordered via monotonic `delivery_index`). `format_overs(26) == "4.2"`.
- **Dismissals:** `bowled`, `caught`, `lbw`, `stumped`, `hit_wicket` (bowler-creditable) and `run_out` (**not** bowler-creditable). Modern caught rule: incoming batter takes strike unless over completes. Rejects impossible combos (e.g., bowled/caught off no-ball).
- **Innings completion:** Structured `completion_reason`: `target_reached` (innings 2 only; precedence over all-out/overs) | `all_out` (10 wickets for 11-player XI) | `overs_complete`. Match-level result logic stays outside M04 (handled by M05).
- **Integer authority:** Runs, balls, wickets, and legal deliveries are authoritative integers; `calculate_run_rate` and `calculate_strike_rate` round deterministically to 2 decimals with `0.0` zero-ball guards.
- **Generator & RNG restore:** Isolated `random.Random(seed)` instance with explicit JSON-safe `serialize_rng_state` / `deserialize_rng_state` converting nested tuple `(version, tuple(625 ints), gauss_next)` cleanly across `json.dumps`/`json.loads`.

## 4. Explicitly Unsupported Rules (Disclosed)
- Dead balls, penalty runs, retired hurt / retired out, timed out, obstructing the field, runner rules, complex overthrow/crossing cases (`runs_batter > 6`), boundary wides, boundary byes/leg-byes, no-ball combined with byes/leg-byes, free-hit restrictions, DLS, and super overs.

## 5. Actual Verification Results
- **`ruff check app tests alembic/env.py`:** `All checks passed!`
- **`pytest tests/test_cricket_engine.py -v`:** **`10 passed in 0.24s`** (incl. AST purity test, deep immutability, all extras rules, 6th-ball double swap, caught modern rule, run-out non-credit, all-out, target chase, invalid events, JSON RNG round-trip, and **600-delivery multi-innings invariant test**).
- **`pytest -v` (full live PG 16 suite):** **`27 passed, 0 skipped, 1 Starlette deprecation warning` in `6.13s`**.
- **Deterministic repeat run (`seed=20261221`, 20-over innings 1):**
  - Run 1: `(total_runs=157, wickets=3, formatted_overs='20.0', delivery_index=123 [120 legal + 3 illegal extras], completion_reason='overs_complete', run_rate=7.85)`
  - Run 2: `(total_runs=157, wickets=3, formatted_overs='20.0', delivery_index=123 [120 legal + 3 illegal extras], completion_reason='overs_complete', run_rate=7.85)` — **IDENTICAL**
