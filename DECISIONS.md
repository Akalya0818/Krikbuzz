# Krikbuzz Live — Architecture Decision Records (ADRs)

## ADR-001: Python 3.13 Isolated Environment
- **Date:** 2026-12-21
- **Status:** Accepted
- **Decision:** Use **Python 3.13** (`py -3.13 -m venv .venv` locally; `python:3.13-slim` in Docker).
- **Rationale:** System has both Python 3.13.9 and 3.14.2. Python 3.13 has mature prebuilt wheels for `argon2-cffi`, `pydantic-core`, `sqlalchemy`, and PostgreSQL drivers, avoiding build delays during the 6-day competition window.

## ADR-002: PostgreSQL 16 via Docker Compose Locally; No Historical Ball Deletion
- **Date:** 2026-12-21
- **Status:** Accepted
- **Decision:** Use PostgreSQL 16 locally via Docker Compose. Never delete historical `deliveries` rows to fit free-tier database storage limits.
- **Consequences:** At 2.5s cadence (`34,560 balls/day` × ~1.5 KB ≈ `51.8 MB/day`), 42 days consumes ~**2.18 GB**. 500 MB capped free DB tiers (e.g., Supabase Free) cannot host 42 days of intact replay history and are disqualified for long-running production.

## ADR-003: Always-On Hosting Selection Deferred to M07 Gate
- **Date:** 2026-12-21
- **Status:** Accepted
- **Decision:** Develop and test locally first. Perform an early public deployment feasibility check right after M07 (Dec 22) and finalize hosting no later than M07. Prefer free hosting (`Oracle Cloud Always Free` Ampere A1 VM if capacity exists), with `Fly.io 512 MB + Managed Postgres Developer` (\$7.69/mo; ~\$10.60–\$12 through Jan 31, 2027) as lowest-cost reliable paid fallback. **No paid services provisioned without explicit user approval.**
- **Rationale:** Verifies public HTTPS/WSS/DB/simulator/reconnect early while avoiding premature spend or ToS-violating artificial keep-alive traffic.

## ADR-004: Defer Redis Until All Mandatory Core Modules Pass
- **Date:** 2026-12-21
- **Status:** Accepted
- **Decision:** Run single-instance in-memory WS hub + PostgreSQL transactional outbox for M01–M21. Keep the event bus behind a clean interface so Redis Pub/Sub plugs in cleanly during bonus M22 only if M00–M21 pass.
- **Rationale:** Keeps local RAM usage low (host has 7.68 GB RAM) and minimizes operational failure modes on the tight Dec 21–26 schedule.

## ADR-005: Transactional Outbox with Strict Ascending `seq` Dispatch
- **Date:** 2026-12-21
- **Status:** Accepted
- **Decision:** Commit `ws_outbox` rows in the same DB transaction as each ball/event. Dispatch per `match_id` strictly in `ORDER BY seq ASC`, using head-of-line retry on failure so later sequences never leapfrog an earlier unpublished delivery.
- **Trade-off:** Slightly higher per-ball write cost (one extra insert per 2.5s tick — trivial for PG 16) in exchange for crash/publish-failure durability and strict ordering guarantees.

## ADR-006: Chunked Replay Backpressure vs Bounded Live Queue
- **Date:** 2026-12-21
- **Status:** Accepted
- **Decision:** Do not buffer historical replay through the 256-message live queue. Stream historical replay (`since < seq <= db_hwm`) in bounded DB chunks directly through the client's single writer task while buffering only concurrently arriving *live* events during the replay window.
- **Rationale:** Ensures a healthy client reconnecting after a prolonged outage (hundreds or thousands of missed deliveries) receives full replay without spurious queue-overflow disconnection, while genuinely stalled live clients still get disconnected (`1013`/`4008`) without slowing healthy fans.

## ADR-007: Optional `cycle` Identifier on Prediction Requests
- **Date:** 2026-12-21
- **Status:** Accepted
- **Decision:** Keep `{ innings, over, bucket }` mandatory for API compatibility; accept an **optional** `cycle` integer. The first-party frontend **must always send `cycle`**.
- **Documented Legacy Ambiguity:** Clients omitting `cycle` are mapped to whichever `match_cycle` is active when the backend acquires the transaction lock. If a match cycle rolls over between when a legacy client rendered the UI and when its request arrives, the request can target the wrong cycle unless rejected by over/innings state validation.

## ADR-008: Continuous 2.5s Simulator Cadence Including Transitions
- **Date:** 2026-12-21
- **Status:** Accepted
- **Decision:** Target 2.5s per delivery (`34,560/day`, `1,451,520` over 42 days). Execute innings and cycle transitions within the same tick cadence (`<= 3s` gap). Guard with PostgreSQL session advisory lock and share `SELECT ... FOR UPDATE` service between simulator and admin `/simulate` endpoint.

## ADR-009: AI Provider Finalized in M10; 6-Ball / 15s Micro-Batching
- **Date:** 2026-12-21
- **Status:** Accepted
- **Decision:** Implement an abstract `LLMProvider` interface in M10 and finalize between Groq (`openai/gpt-oss-20b`), Gemini (`2.5-flash-lite` / `3.1-flash-lite`), or approved low-cost alternative after real token/latency benchmarks. Target 6-ball / max-15s batches (`5,760 batches/day`). Free tiers cannot sustain continuous 24/7 per-ball AI commentary (Gemini free ~10% of a day; Groq free ~2% of a day). Never label template fallback text as AI-generated.

## ADR-010: Secure Env-Based Admin Bootstrap
- **Date:** 2026-12-21
- **Status:** Accepted
- **Decision:** Bootstrap initial admin user idempotently from `ADMIN_EMAIL` and `ADMIN_PASSWORD` env vars on startup (hashed with Argon2). Never hardcode or commit default admin passwords.
