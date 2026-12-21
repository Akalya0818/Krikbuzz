# Krikbuzz Live — Architecture

## 1. System Overview

Krikbuzz Live is a mobile-first, real-time cricket match centre combining a deterministic Python scoring engine, monotonic sequence-based WebSocket delivery with durable recovery, interactive predictions and moderated fan chat, and grounded asynchronous AI features.

```mermaid
flowchart LR
    subgraph Clients["Clients (Mobile & Desktop)"]
        UI["React + TS + Vite UI"]
        Eval["Automated Evaluator / 50+ WS Clients"]
    end

    subgraph Backend["FastAPI Backend (Python 3.13)"]
        API["REST API (Auth, Matches, Predictions, Chat, Ask, Admin)"]
        Svc["Transactional Match Service (Single Authoritative Lock)"]
        Engine["Pure Python Cricket Scoring Engine"]
        Sim["Background Demo Simulator (DB Advisory Lock)"]
        Outbox["Outbox Dispatcher (Ascending Seq + Retry)"]
        WSHub["WS Hub (HWM + Chunked Replay + Single Writer)"]
        AIWorker["Async AI Worker (6-Ball / 15s Batch, Summary)"]
        ModAsk["Moderation & Grounded Ask Pipeline"]
    end

    subgraph Data["PostgreSQL 16 (Authoritative)"]
        PG[("matches, match_cycles, innings, deliveries, ws_outbox, predictions, ai_jobs")]
    end

    Redis[("Redis 7 (Optional M22 Bonus)")]
    LLM["LLM Provider (Groq / Gemini Abstraction)"]

    UI -->|"HTTPS REST + Bearer JWT"| API
    UI <-->|"WSS /ws?matchId=demo&since=seq"| WSHub
    Eval <-->|"HTTPS + WSS"| API
    Eval <-->|"WSS"| WSHub

    Sim -->|"2.5s tick"| Svc
    API -->|"Admin /simulate"| Svc
    Svc --> Engine
    Svc -->|"1 Tx: seq++, rules, outbox, ai_jobs"| PG
    Svc -->|"Post-commit wake signal"| Outbox

    Outbox -->|"Strict ascending seq per match"| WSHub
    PG -.->|"Recovery poll on startup/error"| Outbox

    API --> PG
    API --> ModAsk
    ModAsk --> LLM
    AIWorker -->|"Claim durable jobs"| PG
    AIWorker --> LLM
    AIWorker -->|"Persist + outbox commentary/summary"| PG

    WSHub -.->|"Optional multi-instance (M22)"| Redis
```

## 2. Core Architectural Principles

1. **Deterministic Scoring Authority:** All cricket rules (legal balls, wides, no-balls, byes/leg-byes, strike rotation, wickets, overs, run rate, totals, innings/cycle transitions) live in pure Python (`backend/app/cricket/`). The LLM never computes authoritative match statistics.
2. **PostgreSQL as Single Source of Truth:** UTC `TIMESTAMPTZ`, strict foreign keys, unique constraints, transactional writes, and row-level locking (`SELECT ... FOR UPDATE`). Historical ball deliveries are **never deleted** merely to satisfy free-tier storage caps, preserving complete sequence replay.
3. **Mandatory vs Bonus Separation:** Optional bonus modules (Redis Pub/Sub scaling, PWA offline mode, push notifications, voice Ask) sit cleanly behind adapters and are deferred until every mandatory requirement passes.
4. **Non-Blocking AI Execution:** The live simulator commits deliveries and enqueues durable `ai_jobs` rows without ever awaiting LLM responses.

## 3. High-Level Data & Identity Model

- **Identity & Auth:** `users` (unique normalized email, Argon2 hash, DB role `fan` | `admin`).
- **Cricket Entities:** `teams`, `players`, `matches` (holds atomic `next_seq` monotonic counter).
- **Cycle Isolation:** `match_cycles` (`cycle_number`, `seed`, `status`, timestamps). Demo match loops create a new `match_cycle` while `matches.next_seq` continues monotonically and never resets.
- **Innings & Deliveries:**
  - `innings` (`UNIQUE(cycle_id, innings_no)`).
  - `deliveries` (`UNIQUE(match_id, seq)`, `UNIQUE(innings_id, delivery_index)`), storing full deterministic event data and post-ball scoreboard snapshot. **Never purged.**
  - `over_summaries` (`UNIQUE(innings_id, over_no)`), tracking over runs, completion, and settlement timestamps.
- **Outbox:** `ws_outbox` (`id`, `match_id`, `seq` nullable for non-ball events or monotonic event id, `event_type`, `payload`, `published_at`, `attempts`, `next_retry_at`). Indexed on `(match_id, published_at, seq)`.
- **Predictions:** `predictions` (`UNIQUE(user_id, cycle_id, innings_no, over_no)`), `prediction_settlements` (`UNIQUE(prediction_id)`).
- **Chat:** `chat_messages` (`match_id`, `user_id`, `text`, `moderation_status`, `moderation_reason`).
- **AI:** `ai_jobs` (`kind`, `idempotency_key` unique, `status`, `attempts`, `next_run_at`), `ai_commentary` (`UNIQUE(delivery_id)`, `source`: `template` | `ai`), `innings_summaries` (`UNIQUE(innings_id)` — exactly 3 highlights).
- **Bonus:** `push_subscriptions`.

## 4. Simulator Lifecycle & Concurrency Control

- **Demo format:** Original fictional match (**Deccan Strikers** `DCS` vs **Coastal Falcons** `CSF`), default **6 overs/innings** (`DEMO_OVERS_PER_INNINGS` configurable).
- **`matches.next_seq` semantics:** Unambiguously **"next sequence number to allocate"**, initialized strictly to **`1`**. Inside the delivery transaction, `seq = match.next_seq; match.next_seq = seq + 1`. Never resets across innings, cycles, or restarts.
- **Normal cadence:** Monotonic deadline scheduler (`time.monotonic()`) targeting 1 delivery every **2.5 seconds** (within 2–3s requirement). Overruns log warnings and never spawn overlapping delivery transactions.
- **Throughput baseline:**
  - `60 / 2.5 = 24 deliveries/min`
  - `34,560 deliveries/day`
  - `1,451,520 deliveries` over 42 days (Dec 21, 2026 – Jan 31, 2027)
- **Transition guarantee:** Innings transitions (`target = inn1 + 1`) and match-cycle rollovers (win/loss/tie result + distinct derived cycle seed) commit atomically inside the completing delivery's transaction; next ball fires on the next normal 2.5s tick (`<= 3s` gap).
- **Single authoritative simulator:** Fixed 64-bit PostgreSQL session advisory lock (**`202612210005`**) held on a **dedicated physical connection** for the entire leadership lifetime. Non-leaders stay healthy and retry periodically without generating deliveries.
- **Bounded restart recovery:** `O(balls in active innings)` — loads ONLY the active innings's deliveries (`WHERE innings_id = :id ORDER BY delivery_index ASC`), never scans historical cycles. RNG state is reconstructed inside each transaction from the last committed delivery's JSONB `rng_state` (or `derive_innings_seed(cycle.seed, innings_no)` for ball 1); rolled-back transactions never leak advanced RNG state.
- **Simulator vs Admin `/simulate`:** Both invoke the exact same `advance_match_delivery(match_id)` transactional service holding `SELECT ... FOR UPDATE` on `matches`, active `match_cycles`, and active `innings` rows. Zero outbox publishing happens inside the DB transaction.
- **Maintenance safety:** Set `SIMULATOR_ENABLED=false` during migrations/maintenance. Never run `alembic downgrade` against live demo history.

## 5. WebSocket Delivery & Race-Free Reconnection

> **Delivery semantics:** At-least-once recovery with sequence-based deduplication, providing **effectively-once ordered client processing** (never falsely claiming impossible exactly-once network delivery).

### Protocol
1. Client connects to `/ws?matchId=<id>&since=<seq>`.
2. **Subscribe & Buffer First:** Hub registers a `ClientSession` in `REPLAYING` state with a bounded `live_buffer` queue so live ball commits arriving during replay are retained.
3. **Explicit High-Water Mark (`db_hwm`):** Read a consistent DB snapshot:
   - `db_hwm = COALESCE(MAX(seq), 0)` for `match_id`.
   - Stream historical balls `since < seq <= db_hwm ORDER BY seq ASC` in bounded DB chunks (e.g., 200 rows/page).
4. **Replay Backpressure (No False Disconnects):**
   - Historical replay is **never** stuffed all at once into the 256-message live queue.
   - The session's **single dedicated writer task** pulls replay chunks directly from the cursor and awaits `ws.send_json(...)` with natural TCP/asyncio backpressure.
   - Therefore, a healthy client reconnecting after a long absence (e.g., 2,000 missed balls) is **not** disconnected merely because history exceeds 256 messages.
   - Meanwhile, the bounded `live_buffer` only holds *newly committed live events* arriving while replay is in progress. Only an unrecoverably slow live client whose live queue overflows is closed cleanly (`1013` / `4008`).
5. **Atomic Handoff to LIVE:** After the last chunk up to `db_hwm` is written, drain `live_buffer` in ascending `seq` order, discard any event with `seq <= last_sent_seq`, emit remaining events, and switch state to `LIVE`.
6. **Steady-State Live Fan-Out:** Direct enqueue to bounded per-client `send_queue` (`maxsize=256`); the same single writer task guarantees strict wire ordering per client.
7. **Transactional Outbox (Ascending `seq` Order):**
   - Every committed ball writes a `ws_outbox` row inside the same DB transaction.
   - The outbox dispatcher wakes post-commit and also polls periodically for recovery (if publish failed after DB commit or on restart).
   - For each `match_id`, the dispatcher selects unpublished rows **`ORDER BY seq ASC`** and stops at the first failed/unacknowledged row (head-of-line retry) so a later sequence number **never leapfrogs** an earlier unpublished ball during retries.
8. **Client Hardening:** Track `lastSeq`; ignore `seq <= lastSeq`; recover gaps (`seq > lastSeq + 1`) via `GET /api/matches/:id/balls?since=<lastSeq>`; reconnect with exponential backoff + jitter using `since=<lastSeq>`.

## 6. AI Subsystems & Continuous Cost Model (2.5s Cadence)

- **Commentary micro-batching:** Target **6 deliveries/batch** with a **15-second max flush interval** (`34,560 / 6 = 5,760 batches/day`, `4.0 RPM`, `241,920 batches` over 42 days).
- **Compact structured JSON:** ~410 input + ~195 output tokens/batch (thinking/reasoning disabled or minimized) ≈ **2.36M input / 1.12M output tokens per day**.
- **Template vs AI separation:** Immediate factual placeholder tagged `source: "template"`; updated asynchronously by a separate `{ "type": "commentary", "seq": ..., "source": "ai", "text": "..." }` event once LLM output passes grounding validation.
- **Estimated paid-tier commentary costs (through Jan 31, 2027 — 42 days):**
  - Groq `openai/gpt-oss-20b` (\$0.075 in / \$0.30 out per 1M): **~\$0.51/day** | **~\$3.08** (6d build) | **~\$21.59** (42d)
  - Gemini `gemini-2.5-flash-lite` (\$0.10 in / \$0.40 out per 1M): **~\$0.69/day** | **~\$4.11** (6d build) | **~\$28.79** (42d)
  - Gemini `gemini-3.1-flash-lite` (\$0.25 in / \$1.50 out per 1M): **~\$2.28/day** | **~\$13.65** (6d build) | **~\$95.56** (42d)
- **Final provider selection:** Completed during **M10** after measuring real structured JSON compliance, latency, and reasoning token overhead.
- **Storage projection (never deleting balls):** At ~1.5 KB/ball (row + indexes + commentary + outbox metadata), `34,560 × 1.5 KB ≈ 51.8 MB/day` → **~2.18 GB over 42 days**. Any DB tier capped at 500 MB (e.g., Supabase Free) is **disqualified** for 42-day continuous operation without deleting history.

## 7. Security & Observability Baseline

- Argon2 password hashing (`argon2-cffi`); short-lived JWT Bearer tokens; DB-enforced roles.
- Env-based admin bootstrap (`ADMIN_EMAIL`, `ADMIN_PASSWORD`); no secrets in Git or logs.
- Explicit CORS & WebSocket `Origin` validation.
- Chat moderation **fails closed** (never broadcasts unmoderated messages); rate limit 5 msg / 10s per fan per match (HTTP 429).
- Ask the Match uses read-only typed retrieval tools + evidence packet + numeric grounding validator (zero unrestricted SQL).
- Structured JSON logs with request correlation IDs and commentary backlog lag metrics.
