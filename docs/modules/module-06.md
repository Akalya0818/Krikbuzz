# Module 06 — Match APIs & Persistent Sequence Replay

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 21, 2026  

## 1. Objective
Expose public read-only match listing, full deterministic match detail/scorecards, and mandatory sequence-based replay (`GET /api/matches/{match_id}/balls?since=<seq>`) backed by a single canonical ball-event projector and consistent `REPEATABLE READ READ ONLY` PostgreSQL snapshots.

## 2. Files Created / Updated
- Backend: `app/services/events.py`, `app/schemas/matches.py`, `app/services/match_queries.py`, `app/services/match_service.py` (refactored to share `build_canonical_ball_event`), `app/api/matches.py`
- Tests: `tests/test_match_apis.py`
- Docs: `API_CONTRACT.md`, `REQUIREMENTS_TRACEABILITY.md`, `PROGRESS.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/modules/module-06.md`

## 3. Architecture & Snapshot Design
- **Canonical event projector (`app/services/events.py`):** Shared by M05 `ws_outbox`, M06 REST replay, and upcoming M07 WebSocket fan-out — zero format drift. Includes `batterId`/`batter`, `nonStrikerId`/`nonStriker`, `bowlerId`/`bowler`, `scoreboard`, `commentary` (`null` when missing; `"template"` clearly labeled), and UTC ISO-8601 `createdAt`.
- **Snapshot consistency:** Every read endpoint executes `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY` immediately at transaction start — `lastSeq`, scoreboard, scorecards, high-water mark, and replay rows all come from one MVCC snapshot with zero write locks blocking simulator writes.
- **High-water-mark streaming replay:** Captures `COALESCE(MAX(seq), 0)` first, returns exact `{"balls":[]}` immediately if `since >= hwm`, otherwise streams valid `application/json` in bounded 250-row keyset chunks (`since < seq <= hwm ORDER BY seq ASC`) closing the DB session deterministically in `finally`.
- **Zero N+1:** Bulk-loads team, player, cycle, and innings metadata once per request; joins optional `ai_commentary` via `LEFT OUTER JOIN` so missing commentary never omits a delivery.

## 4. Exact Verification Results (Live PostgreSQL 16.16)
- **`ruff check app tests alembic/env.py`:** `All checks passed!`
- **`pytest -v` (full live PG 16 suite):** **`39 passed, 0 skipped, 1 Starlette deprecation warning` in `21.04s`**
  - `test_match_apis.py` (4/4): list/detail/404/exact empty `{"balls":[]}`/`422` validation (`-1`, `abc`, BIGINT overflow); continuity across innings + outbox core parity + missing commentary returns `null` + N+1 query count `<= 10` + scorecard accuracy (wide, bye, non-bowler run-out, current over incl. wide); HWM stops strictly before concurrent commit + chunked streaming JSON validity; `uq_deliveries_match_seq` index usability confirmed.
- **Live Docker `EXPLAIN ANALYZE` (`290` live `demo` rows):**
  - Small tail (`seq > 250`, 40 rows): **`Bitmap Index Scan on uq_deliveries_match_seq`** — Execution Time: **`0.349 ms`**.
  - 250-row chunk (`enable_seqscan = off`, 250 rows): **`Index Scan using uq_deliveries_match_seq`** — Execution Time: **`0.129 ms`**.
  - *(Note: On small tables < ~500 rows Postgres may choose `Seq Scan` by cost estimation; timings reflect small dev dataset only, not final production scale.)*
- **Live HTTP Smoke Tests (`http://localhost:8000`, `demo` at Cycle 5, `lastSeq=317`):**
  - `GET /api/matches` → `200` (`183.9ms`)
  - `GET /api/matches/demo` → `200` (`99.6ms`)
  - `GET /api/matches/demo/balls?since=0` → `200` (`654.8ms`, 317 balls, `seq 1..317`)
  - `GET /api/matches/demo/balls?since=312` → `200` (`72.1ms`, 5 balls)
  - `GET /api/matches/demo/balls?since=9999999` → `200`, exact body `{"balls":[]}`
  - Unknown match → `404`; invalid `since` → `422`.

## 5. Known Limitations
- Streaming replay keeps one read-only DB connection checked out while streaming very large histories to slow HTTP clients (acceptable for our pool size now; revisit if huge public fanouts hit `since=0`).
- `transition` and `cycleResult` are populated on live/outbox events; historical REST replay returns `null` for those two optional metadata fields (core event fields match 100%).
