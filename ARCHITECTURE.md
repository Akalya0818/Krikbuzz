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
- **Simulator vs Admin `/simulate` vs Prediction Submit (Global Lock Order):** All three acquire row locks strictly in order: **`matches` → active `match_cycles` → active `innings`** (`SELECT ... FOR UPDATE`), preventing circular-wait deadlocks and racing cleanly. Zero outbox publishing happens inside DB transactions.
- **Maintenance safety:** Set `SIMULATOR_ENABLED=false` during migrations/maintenance. Never run `alembic downgrade` against live demo history.

## 5. WebSocket Delivery & Race-Free Reconnection

> **Delivery semantics:** At-least-once recovery with sequence-based deduplication, providing **effectively-once ordered client processing** (never falsely claiming impossible exactly-once network delivery).

### Protocol & State Machine
1. Client connects to `/ws?matchId=<id>&since=<seq>` (`since` defaults to `0`, `0..BIGINT max`; invalid `matchId`/`since`/disallowed browser `Origin` closes with `1008`; non-browser clients omitting `Origin` are permitted).
2. **Subscribe-Before-Replay:** Hub registers `ClientSession` in `REPLAYING` state BEFORE any replay DB query executes, protecting every `REPLAYING`/`DRAINING`/`LIVE`/`CLOSED` transition with an explicit per-session **`asyncio.Lock`**.
3. **Bounded DB Concurrency & Pool Safety:** `ws_replay_concurrency` (`asyncio.Semaphore`, default `4`) bounds concurrent replay reads; each chunk uses a **short-lived** DB session inside `asyncio.to_thread` — never holding a DB connection for the WebSocket lifetime or blocking the asyncio event loop.
4. **Explicit High-Water Mark (`db_hwm`) & Replay Backpressure:** Capture `hwm = COALESCE(MAX(seq), 0)`, stream immutable deliveries `since < seq <= hwm` in 200-row chunks directly through the client's **single dedicated writer task** with natural awaited send backpressure (a healthy client replaying > 256 balls completes cleanly).
5. **Lock-Protected Drain-to-Live Handoff:** Repeat-drain loop pops `live_buffer` batches, skips `seq <= last_sent_seq`, awaits ordered send, and sets `LIVE` **only while holding `session.state_lock` when `live_buffer` is empty** — impossible for newly arriving live events to overtake buffered predecessors.
6. **Single Writer & Slow-Client Isolation:** Exactly one writer task calls `websocket.send_json`; updates `last_sent_seq` strictly *after* send completes; emits JSON `{"type":"ping","ts":"..."}` heartbeats on idle timeout (no extra heartbeat task, no pong required). Slow clients whose bounded live queue (`maxsize=256`) fills or send times out (`5s`) close cleanly with **`1013`**.
7. **Transactional Outbox Dispatcher (`BallOutboxDispatcher`):** Single-leader PostgreSQL advisory lock **`202612210007`** on a dedicated `AUTOCOMMIT` connection with three strictly separated lanes per match (never combining nullable `seq` with `seq NULLS LAST`):
   - **Phase 1 — Ball lane:** `event_type="ball"` strict head-of-line `ORDER BY seq ASC, id ASC` (no `SKIP LOCKED` leapfrogging); poison/malformed rows log `CRITICAL` and halt visibly; woken post-commit by simulator, `/simulate`, and chat POST with `0.25s` (`<= 0.5s`) fallback poll.
   - **Phase 2 — Causal settlement lane (M08):** `prediction_settled` and `leaderboard` dispatched strictly after any unpublished ball with `ball.seq <= row.seq` is published.
   - **Phase 3 — Dedicated chat lane (M09):** `event_type="chat"` (`seq=NULL`, `idempotency_key="chat:{msg_id}"`) dispatched in insertion `id ASC` order; poison/retry halts only the chat lane and never blocks ball delivery or alters `ClientSession.last_sent_seq`.
   - **Phase 4 — Dedicated commentary lane (M11):** `event_type="commentary"` (`seq=<ball_seq>`, `idempotency_key="commentary:{match_id}:{seq}"`) dispatched in insertion `id ASC` order; poison/retry halts only the commentary lane and never blocks ball delivery or alters `ClientSession.last_sent_seq`.
8. **Shutdown Order:** Stop simulator → stop outbox dispatcher (leaving unpublished rows recoverable) → close WS clients with `1001` & cancel writer tasks.

## 6. AI Subsystems & Continuous Cost Model (2.5s Cadence)

- **AI Innings Summary (M13):** `POST /api/matches/{id}/innings/{innings_no}/summary` builds a read-only `REPEATABLE READ` evidence packet for a completed innings (reusing M04 scorecards + maidens, economy, partnerships, fall of wickets, scaled powerplay/middle/death phases, and turning points), guards concurrency with a per-`innings_id` in-process lock + DB `UNIQUE(innings_id)`, calls M10's `LLMProvider` outside DB locks, validates all **3** highlights + assessment deterministically, and persists to `innings_summaries` (`source='ai'` on pass, honest `source='template'` fallback on hallucination or outage).
- **Ask the Match (M12):** Public `POST /api/matches/{id}/ask` executes a short `REPEATABLE READ READ ONLY` snapshot building a bounded `evidence` packet (reusing M04 deterministic engine stats + partnership + fall of wickets + required run rate + recent overs/deliveries + completed cycle summary), commits/closes DB **before** calling M10's `LLMProvider`, then validates every score/target/over/stat/player name/secret pattern deterministically (`verified: false` safe fallback if unverified).
- **M10 AI Moderation Boundary (Two Short Transactions):**
  - Chat moderation uses `app/ai/provider.py` (`LLMProvider` protocol with `GroqProvider`, `GeminiProvider`, and test-only `FakeLLMProvider`, using existing `httpx`) and `app/ai/moderation.py` (`AIChatModerator` + strict Pydantic `ModerationOutput`).
  - `POST /api/matches/{id}/chat` runs **Tx 1** (match + `pg_advisory_xact_lock` rate limit, releasing lock before HTTP) → **external LLM moderation** (fail closed `503` on missing key/timeout/outage/malformed JSON/invalid schema, zero DB rows) → **Tx 2** (re-check rate limit, persist `rejected` without outbox `422`, or persist `approved` + `ws_outbox` atomically `201` with post-commit wake).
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

## 10. Full System Overview (M00–M26)

```mermaid
flowchart LR
    Client["React 19 PWA + SW + Voice"] -->|HTTPS REST / JWT| API["FastAPI Backend"]
    Client <-->|WSS /ws?matchId&since| Hub["MatchWebSocketHub (Single Writer)"]
    API --> PG[("PostgreSQL 16 (Authoritative)")]
    Sim["DemoMatchSimulator (Advisory Lock)"] --> PG
    PG --> Outbox["ws_outbox Dispatcher (Advisory Lock)"]
    Outbox --> Hub
    Hub <-->|Optional Pub/Sub| Redis[("Redis 7 (Ephemeral Fan-Out)")]
    API --> LLM["Groq / Gemini Provider (Fail-Closed 503)"]
    PG --> Comm["CommentaryWorker (6-ball/15s)"]
    Comm --> LLM
    PG --> Push["PushService (VAPID-ready / Opt-in)"]
```

- **Optional Redis (M22):** Ephemeral Pub/Sub cross-instance WS fan-out (`REDIS_ENABLED=false` default); PostgreSQL & `ws_outbox` remain sole durable authorities.
- **PWA & Offline (M23):** Zero-dependency `manifest.webmanifest`, strict allowlist `sw.js`, bounded public scorecard cache labeled stale offline.
- **Web Push (M24):** User-owned `push_subscriptions`, server-enforced `notification_preferences`, idempotent `notification_jobs`, same-origin `notificationclick`.
- **Voice Ask (M25):** Browser-native `SpeechRecognition` / `SpeechSynthesis` reusing M12 `/ask` with zero audio/transcript persistence.
