# Module 02 — PostgreSQL Schema, Constraints & Alembic Migrations

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 21, 2026  

## 1. Objective
Implement the complete normalized SQLAlchemy 2.0 schema (15 tables), PostgreSQL 16 constraints/partial indexes, UTC `TIMESTAMPTZ` columns, transactional outbox, and deterministic reversible Alembic initial migration (`3c4b262ba623`).

## 2. Files Created / Updated
- `backend/app/db/__init__.py`, `base.py`, `session.py`, `models.py`
- `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/script.py.mako`
- `backend/alembic/versions/3c4b262ba623_initial_schema.py`
- `backend/tests/test_schema_constraints.py`
- `DATABASE_DESIGN.md`, `docs/modules/module-02.md`, `PROGRESS.md`, `CHANGELOG.md`, `AI_USAGE.md`

## 3. Verification Results (Actual — Live PostgreSQL 16.16)
- **`alembic upgrade head` (1st run):** `Running upgrade -> 3c4b262ba623, initial schema` → `3c4b262ba623 (head)`.
- **`alembic check`:** `No new upgrade operations detected.` (zero metadata/DB drift).
- **`alembic downgrade base` (empty dev DB only):** Dropped all 15 app tables & indexes cleanly; only `alembic_version` remained; zero orphaned enum types.
- **`alembic upgrade head` (2nd run):** Restored all 15 tables + `alembic_version` cleanly (`3c4b262ba623 (head)`).
- **`pytest -v` (with `LIVE_POSTGRES_TEST_URL`):** **11 passed, 0 skipped** (includes live schema/index inspection, normalization/legality/runs-sum/RESTRICT/highlights/outbox/commentary-upgrade tests, and real two-connection concurrency tests for duplicate normalized email & duplicate prediction).
- **`ruff check app tests alembic/env.py`:** Passed (`All checks passed!`) after formatting.
- **Dev DB cleanliness:** 0 leftover test rows across `users`, `matches`, `deliveries`, `predictions`, `ws_outbox`.
- **Docker Compose health:** `krikbuzz-postgres` and `krikbuzz-backend` both `healthy`.

## 4. Schema Decisions & Trade-Offs
- **Named `CHECK` constraints over custom PG `ENUM` types:** Avoids painful `ALTER TYPE` migrations and orphaned enum types on downgrade while maintaining strict DB enforcement.
- **Omitted `matches.active_cycle_id`:** Replaced with partial unique index `uq_match_cycles_one_active` to eliminate circular FK risk and prevent cross-match references.
- **Normalized `predictions` (`UNIQUE(user_id, innings_id, over_no)`):** Eliminates redundant `cycle_id`/`innings_no` mismatch bugs.
- **`ON DELETE RESTRICT` across all FKs:** Prevents accidental cascade deletion of cricket history, predictions, settlements, or outbox rows.
- **Denormalized `deliveries.match_id` & `cycle_id`:** Kept solely for join-free `(match_id, seq)` replay; enforced by M05 single transactional write path.
