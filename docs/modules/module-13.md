# Module 13 — AI Innings Summary

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 23, 2026  

## 1. Objective
Implement a grounded, idempotent AI innings summary system using existing PostgreSQL `innings_summaries` (`UNIQUE(innings_id)`, CHECK constraint requiring **exactly 3** highlights), M04 deterministic cricket calculations, and M10's `LLMProvider` abstraction, with strict factual validation and deterministic fallback.

## 2. Database Schema Changes
- **None (zero Alembic migration required).** Verified live `innings_summaries` via `psql \d innings_summaries`:
  - `innings_id UUID NOT NULL UNIQUE FK innings(id) ON DELETE RESTRICT`
  - `highlights JSONB NOT NULL` (`CHECK jsonb_typeof = 'array' AND jsonb_array_length = 3`)
  - `source VARCHAR(16)` (`'template' | 'ai'`), `model VARCHAR(80)` (`ai` requires non-null `model`).

## 3. Files Created & Modified
- **Created:** `backend/app/schemas/summaries.py`, `backend/app/ai/summaries.py`, `backend/app/services/summaries.py`, `backend/app/api/summaries.py`, `backend/tests/test_summaries.py`, `docs/modules/module-13.md`
- **Modified:** `backend/app/main.py`, `API_CONTRACT.md`, `ARCHITECTURE.md`, `SECURITY.md`, `REQUIREMENTS_TRACEABILITY.md`, `PROGRESS.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/modules/module-12.md`

## 4. Architecture & Idempotent Flow
1. **Read-only snapshot (`build_innings_evidence_packet`):** Runs one `REPEATABLE READ READ ONLY` transaction (~`10` SQL queries), committed/closed **before** any external LLM call. Computes:
   - Overview (team, score, overs, wickets, extras, fours, sixes, run rate, target/result)
   - Batting analysis (top 3 performers, lower-order contributions, all batters, partnerships, highest partnership)
   - Bowling analysis (best 3 performers, all bowlers with maidens & economy)
   - Progression (scaled powerplay/middle/death phases: `1–2/3–4/5–6` for 6-over demo, `1–6/7–15/16–20` for T20; over-by-over; fall of wickets)
   - Data-backed turning points (multi-wicket over, high-scoring over `>= 10`, key partnership `>= 15`, first breakthrough)
2. **Concurrency guard:** Fast-path check returns existing `innings_summaries` row (`cached=true`, `0` LLM calls). On cache miss, an in-process per-`innings_id` `threading.Lock` ensures simultaneous requests trigger **at most 1 LLM call**, and PostgreSQL `INSERT ... ON CONFLICT (innings_id) DO NOTHING` guarantees cross-process uniqueness.
3. **Validation & fallback:** `validate_summary_output` verifies exactly 3 highlights, rejects bad scores, targets, overs (with rate-context allowance), unsupported stats, invented player names, and prompt/secret leaks. Failed validation or LLM outage falls back cleanly to verified deterministic `source='template'` (`model=NULL`, `fallbackReason` set).

## 5. API Contract
- `GET /api/matches/{match_id}/summaries` — Public; lists persisted summaries for latest cycles (`0` LLM calls).
- `GET /api/matches/{match_id}/innings/{innings_no}/summary?cycle=<n>` — Public; `200` persisted summary, `404` missing/ungenerated, `409` still `in_progress`.
- `POST /api/matches/{match_id}/innings/{innings_no}/summary` — Public; optional `{"cycle": <int>}`, `extra="forbid"`, idempotent `200`, `404` missing, `409` still `in_progress`, `422` invalid `innings_no`/body.

## 6. Exact Verification Results
- **`ruff check app tests alembic/env.py`:** `All checks passed!`
- **`pytest -v` (full live PostgreSQL 16 suite):** **`70 passed, 0 skipped, 1 Starlette deprecation warning` in `39.97s`**
  - `test_phase_ranges_and_validator_pure` (6-over & 20-over phases, deterministic 3 highlights, 5 rejection classes) PASSED
  - `test_in_progress_409_validation_ai_idempotency_and_concurrency` (`404`, `422`, `409`, 3-over high-scoring innings 1 with maiden+wicket & `18`-run over, `source='ai'`, repeat `cached=true`, `GET` single/list, successful chase innings 2, 5 concurrent requests → **`fake.call_count == 1`**, `<= 20` SQL queries) PASSED
  - `test_hallucination_and_provider_outage_fallback_to_template` (10-wicket all-out innings 1 hallucination → `source='template'`, `validation_failed:...`; innings 2 timeout → `source='template'`, `provider_unavailable:...`) PASSED
- **Live Docker Rebuild (`LLM_PROVIDER=groq`, unkeyed):**
  - `krikbuzz-backend`: healthy in **`5s`**, **`70.14 MiB`** RAM (`1.87%`)
  - `krikbuzz-postgres`: **`71.24 MiB`** RAM (`1.90%`)
  - `/api/health`: `200` (`71.2 ms`)
  - `/api/health/realtime`: `unpublishedBallBacklog: 0`, `poisonEvents: 0`, `outboxIsLeader: true`, `simulatorIsLeader: true`, `commentaryIsLeader: false`
- **Live `demo` Cycle 35 Smoke (`Deccan Strikers won by 1 run(s)`):**
  - Evidence retrieval: **`118.3 ms`**, **`10` SQL queries**, **`4,522 bytes`**, `26` allowed names
  - First `POST` (unkeyed fallback persisted): **`200` (`63.1 ms`)**, `source="template"`, `cached=false`, `reason="provider_unavailable:LLMUnavailableError"`, 3 factual highlights:
    1. `"Deccan Strikers finished on 66/3 in 6.0 overs (RR 11.0)."`
    2. `"Rohan Deshmukh scored 37 runs off 19 balls; Yashwant Pawar took 1 wickets for 11 runs in 1.0 overs."`
    3. `"Over 5 yielded 15 runs (highest-scoring over of the innings)."`
  - Second `POST` (idempotent cache hit): **`200` (`39.0 ms`)**, `cached=true`
  - `GET .../summary`: **`200` (`52.1 ms`)**
  - Smoke summary row cleaned up; zero `demo` deliveries modified or deleted.

## 7. Known Limitations
- Default unkeyed Docker container falls back honestly to verified `source='template'` summaries; live LLM latency/token benchmarks remain pending user-supplied `GROQ_API_KEY`/`GEMINI_API_KEY`.
- Minor singular/plural polish: deterministic highlight `"1 wickets"` can be polished to `"1 wicket"` during M17 UI review.
- One harmless `starlette.testclient` `anyio.abc.BlockingPortal` deprecation warning remains in pytest.
- Frontend UI (M14–M18), E2E (M19), production deploy (M20), and 50-client final validation (M21) remain next.
