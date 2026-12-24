# Krikbuzz Live — Database Design

**Engine:** PostgreSQL 16 (`TIMESTAMPTZ` UTC storage, `gen_random_uuid()` built-in UUID PKs)  
**ORM:** SQLAlchemy 2.0 typed declarative mappings (`backend/app/db/models.py`)  
**Migrations:** Alembic (`backend/alembic/versions/3c4b262ba623_initial_schema.py`)  
**Domain Integrity Policy:** Use named `CHECK` constraints instead of custom PostgreSQL `ENUM` types (easier evolution, zero orphaned enum types on downgrade). All foreign keys use explicit **`ON DELETE RESTRICT`** so authoritative cricket history, predictions, settlements, and outbox rows can never disappear through accidental cascades.

---

## Key Global Invariants

1. **Email normalization & concurrency:** `users.email` must be trimmed & lowercase (`ck_users_email_normalized`) AND has a functional unique index `uq_users_email_lower` on `lower(email)`. Concurrent case-variant signups fail atomically at DB level.
2. **No circular `active_cycle_id` FK:** `matches.active_cycle_id` is intentionally omitted. `match_cycles` enforces at most one active cycle per match via partial unique index `uq_match_cycles_one_active` (`WHERE status = 'active'`). A match can never point to another match's cycle.
3. **No redundant inconsistent prediction identity:** `predictions` stores `(user_id, innings_id, over_no)` with `UNIQUE(user_id, innings_id, over_no)`. Because `innings_id` uniquely determines `(cycle_id, innings_no)` and `cycle_id` determines `match_id`, cross-cycle/cross-innings disagreement is structurally impossible.
4. **Monotonic never-reset sequence:** `matches.next_seq` (`BIGINT`) increments strictly across innings and match cycles. Historical `deliveries` rows are **never deleted** to satisfy free-tier storage limits.
5. **`ball_in_over` legality semantics:** For legal deliveries (`is_legal = true`), `ball_in_over` is the 1-indexed legal delivery ordinal (`1..6`). For illegal deliveries (wides and no-balls, `is_legal = false`), `ball_in_over` is strictly **`NULL`**. Wides/no-balls never increment the legal ball count. `delivery_index` tracks the monotonic order of *all* deliveries (legal + illegal) within the innings.
6. **`ai_commentary` template → AI upgrade:** `UNIQUE(delivery_id)` guarantees exactly one authoritative commentary record per delivery. Initial placeholder rows (`source = 'template'`, `model = NULL`) are **`UPDATE`d in place** to `source = 'ai'` with the validated `model` once LLM output passes grounding checks — the unique constraint never blocks that transition.
7. **Ordered outbox retry:** `ws_outbox` has `idempotency_key UNIQUE`, requires non-null `seq` on `event_type = 'ball'`, enforces `uq_ws_outbox_ball_match_seq` (`WHERE event_type = 'ball'`), permits `seq = NULL` for non-ball events, and provides partial index `ix_ws_outbox_unpublished_poll` on `(match_id, seq ASC NULLS LAST, id) WHERE published_at IS NULL`.

---

## Table Reference

### 1. `users`
- **PK:** `id` (`UUID`)
- **Columns:** `email` (`VARCHAR(320)` NOT NULL), `password_hash` (`TEXT` NOT NULL — Argon2), `name` (`VARCHAR(120)` NOT NULL), `role` (`VARCHAR(16)` default `'fan'`), `created_at`, `updated_at` (`TIMESTAMPTZ` UTC)
- **Indexes/Unique:** `uq_users_email_lower` (`UNIQUE` on `lower(email)`)
- **Checks:** `email = lower(btrim(email)) AND length(btrim(email)) > 3`; `char_length(btrim(name)) >= 1`; `role IN ('fan', 'admin')`

### 2. `teams`
- **PK:** `id` (`UUID`)
- **Columns:** `name` (`VARCHAR(100)` UNIQUE), `short_code` (`VARCHAR(10)` UNIQUE), `created_at`
- **Checks:** `char_length(btrim(name)) >= 1`; `short_code = upper(btrim(short_code)) AND char_length(short_code) BETWEEN 2 AND 10`

### 3. `players`
- **PK:** `id` (`UUID`)
- **FK (`ON DELETE RESTRICT`):** `team_id → teams.id`
- **Columns:** `name` (`VARCHAR(120)`), `player_role` (`VARCHAR(24)`), `batting_order` (`SMALLINT`), `created_at`
- **Unique:** `uq_players_team_batting_order(team_id, batting_order)`
- **Checks:** `player_role IN ('batter','bowler','all_rounder','wicketkeeper')`; `batting_order BETWEEN 1 AND 15`; non-empty `name`

### 4. `matches`
- **PK:** `id` (`VARCHAR(64)` — stable external ID e.g. `'demo'`)
- **FKs (`ON DELETE RESTRICT`):** `team_a_id → teams.id`, `team_b_id → teams.id`
- **Columns:** `title`, `overs_per_innings` (`SMALLINT` default `20`), `status` (default `'scheduled'`), `next_seq` (`BIGINT` default `0`), `created_at`, `updated_at`
- **Checks:** non-empty `id`; `team_a_id <> team_b_id`; `overs_per_innings BETWEEN 1 AND 50`; `status IN ('scheduled','live','completed')`; `next_seq >= 0`

### 5. `match_cycles`
- **PK:** `id` (`UUID`)
- **FKs (`ON DELETE RESTRICT`):** `match_id → matches.id`, `winner_team_id → teams.id` (nullable)
- **Columns:** `cycle_number` (`INT`), `seed` (`BIGINT`), `status` (default `'active'`), `result_summary` (nullable), `ended_at` (nullable `TIMESTAMPTZ`), `created_at`
- **Unique / Partial Unique:** `uq_match_cycles_match_number(match_id, cycle_number)`; `uq_match_cycles_one_active(match_id) WHERE status = 'active'`
- **Checks:** `cycle_number >= 1`; `status IN ('active','completed')`; `ended_at` non-null iff `status = 'completed'`

### 6. `innings`
- **PK:** `id` (`UUID`)
- **FKs (`ON DELETE RESTRICT`):** `cycle_id → match_cycles.id`, `batting_team_id → teams.id`, `bowling_team_id → teams.id`
- **Columns:** `innings_no` (`SMALLINT`), `total_runs`, `wickets`, `legal_deliveries`, `target_runs` (nullable), `status` (default `'pending'`), `completed_at` (nullable), `created_at`, `updated_at`
- **Unique / Partial Unique:** `uq_innings_cycle_number(cycle_id, innings_no)`; `uq_innings_one_active(cycle_id) WHERE status = 'in_progress'`
- **Checks:** `innings_no IN (1, 2)`; `batting_team_id <> bowling_team_id`; `total_runs >= 0`; `wickets BETWEEN 0 AND 10`; `legal_deliveries >= 0`; `target_runs IS NULL OR target_runs >= 1`; `status IN ('pending','in_progress','completed')`; `completed_at` non-null iff `status = 'completed'`

### 7. `deliveries` *(Historical — Never Deleted)*
- **PK:** `id` (`UUID`)
- **FKs (`ON DELETE RESTRICT`):** `match_id → matches.id`, `cycle_id → match_cycles.id`, `innings_id → innings.id`, `batter_id → players.id`, `non_striker_id → players.id`, `bowler_id → players.id`, `dismissed_player_id → players.id` (nullable)
- **Columns:** `seq` (`BIGINT`), `delivery_index` (`INT`), `over_no` (`SMALLINT`, 1-indexed), `ball_in_over` (`SMALLINT` nullable — `1..6` legal, `NULL` illegal), `is_legal`, `extra_type`, `runs_batter`, `runs_extras`, `total_runs`, `is_wicket`, `dismissal_type`, `post_runs`, `post_wickets`, `post_legal_balls`, `rng_state` (`JSONB`), `created_at`
- **Note on denormalization:** `match_id` and `cycle_id` are stored alongside `innings_id` specifically to support join-free `(match_id, seq)` replay scans. Consistency is enforced by the single authoritative transactional write service (`advance_match_delivery`, M05).
- **Unique / Indexes:** `uq_deliveries_match_seq(match_id, seq)` (starts with `(match_id, seq)` for fast replay); `uq_deliveries_innings_index(innings_id, delivery_index)`; `ix_deliveries_innings_over(innings_id, over_no, delivery_index)`
- **Checks:** `seq >= 1`; `delivery_index >= 1`; `over_no >= 1`; `ball_in_over` `1..6` iff `is_legal` else `NULL`; `extra_type` matches `is_legal`; `runs_batter >= 0`, `runs_extras >= 0`, `total_runs >= 0`, `runs_batter + runs_extras = total_runs`; wicket fields consistent; `batter_id <> non_striker_id`; `post_runs >= 0`; `post_wickets BETWEEN 0 AND 10`; `post_legal_balls >= 0`

### 8. `over_summaries`
- **PK:** `id` (`UUID`)
- **FKs (`ON DELETE RESTRICT`):** `innings_id → innings.id`, `bowler_id → players.id`
- **Columns:** `over_no`, `runs_total`, `wickets`, `legal_balls`, `is_complete`, `settled_at` (nullable), `created_at`, `updated_at`
- **Unique:** `uq_over_summaries_innings_over(innings_id, over_no)`
- **Checks:** `over_no >= 1`; `runs_total >= 0`; `wickets BETWEEN 0 AND 6`; `legal_balls BETWEEN 0 AND 6`; `is_complete = true` iff `legal_balls = 6`

### 9. `predictions`
- **PK:** `id` (`UUID`)
- **FKs (`ON DELETE RESTRICT`):** `user_id → users.id`, `innings_id → innings.id`
- **Columns:** `over_no` (`SMALLINT`), `bucket` (`VARCHAR(8)`), `status` (default `'pending'`), `created_at`, `updated_at`
- **Unique / Indexes:** `uq_predictions_user_innings_over(user_id, innings_id, over_no)`; `ix_predictions_innings_over_status(innings_id, over_no, status)`
- **Checks:** `over_no >= 1`; `bucket IN ('0-5','6-10','11+')`; `status IN ('pending','settled','void')`

### 10. `prediction_settlements`
- **PK:** `id` (`UUID`)
- **FK (`ON DELETE RESTRICT`):** `prediction_id → predictions.id` (`UNIQUE`)
- **Columns:** `actual_runs`, `actual_bucket`, `points`, `is_exact`, `created_at`
- **Checks:** `actual_runs >= 0`; `actual_bucket IN ('0-5','6-10','11+')`; `points IN (0, 3, 10)`; `is_exact = true` iff `points = 10`

### 11. `chat_messages`
- **PK:** `id` (`UUID`)
- **FKs (`ON DELETE RESTRICT`):** `match_id → matches.id`, `user_id → users.id`
- **Columns:** `text` (`VARCHAR(500)`), `moderation_status`, `moderation_reason` (nullable), `created_at`
- **Index:** `ix_chat_messages_match_created(match_id, created_at)`
- **Checks:** `char_length(btrim(text)) BETWEEN 1 AND 500`; `moderation_status IN ('approved','rejected','pending')`
- **M09 usage note (no schema migration):** M09 stores unmoderated plain-text messages with `moderation_status='pending'` and `moderation_reason='m09_unmoderated_deferred_to_m10'` until M10 replaces the moderation seam with fail-closed AI moderation. Rate limiting uses transaction-scoped `pg_advisory_xact_lock` keyed on BLAKE2b(`match_id:user_id`) and PostgreSQL `func.now()`.

### 12. `ai_jobs`
- **PK:** `id` (`UUID`)
- **FK (`ON DELETE RESTRICT`):** `match_id → matches.id`
- **Columns:** `kind`, `idempotency_key` (`UNIQUE`), `payload` (`JSONB`), `status`, `attempts`, `max_attempts`, `next_run_at`, `last_error`, `created_at`, `updated_at`
- **Partial Index:** `ix_ai_jobs_pending_poll(status, next_run_at) WHERE status IN ('pending','failed')`
- **Checks:** `kind IN ('commentary_batch','innings_summary')`; `status IN ('pending','processing','completed','failed','dead_letter')`; `attempts >= 0`; `max_attempts >= 1`; `attempts <= max_attempts`

### 13. `ai_commentary`
- **PK:** `id` (`UUID`)
- **FKs (`ON DELETE RESTRICT`):** `delivery_id → deliveries.id` (`UNIQUE`), `match_id → matches.id`
- **Columns:** `seq` (`BIGINT`), `text` (`TEXT`), `source`, `model` (nullable), `created_at`, `updated_at`
- **Unique:** `uq_ai_commentary_delivery_id`, `uq_ai_commentary_match_seq(match_id, seq)`
- **Checks:** `seq >= 1`; non-empty `text`; `source IN ('template','ai')`; `source = 'ai'` requires non-null `model`

### 14. `innings_summaries`
- **PK:** `id` (`UUID`)
- **FK (`ON DELETE RESTRICT`):** `innings_id → innings.id` (`UNIQUE`)
- **Columns:** `highlights` (`JSONB`), `source`, `model` (nullable), `created_at`
- **Checks:** `jsonb_typeof(highlights) = 'array' AND jsonb_array_length(highlights) = 3`; `source IN ('template','ai')`; `source = 'ai'` requires non-null `model`

### 15. `ws_outbox`
- **PK:** `id` (`BIGINT` IDENTITY)
- **FK (`ON DELETE RESTRICT`):** `match_id → matches.id`
- **Columns:** `idempotency_key` (`UNIQUE`), `seq` (`BIGINT` nullable), `event_type`, `payload` (`JSONB`), `published_at` (nullable), `attempts`, `next_retry_at`, `created_at`
- **Partial Indexes:** `uq_ws_outbox_ball_match_seq(match_id, seq) WHERE event_type = 'ball'`; `ix_ws_outbox_unpublished_poll(match_id, seq ASC NULLS LAST, id) WHERE published_at IS NULL`
- **Checks:** `seq IS NULL OR seq >= 1`; `attempts >= 0`; `event_type IN ('ball','commentary','chat','leaderboard','prediction_settled','innings_summary')`; `event_type = 'ball'` requires `seq IS NOT NULL`

---

## Migration Safety Note
`alembic downgrade base` is destructive and must **only** be run on empty development/test databases — never on a database containing live match history.
