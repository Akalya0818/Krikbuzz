# KrikBuzz Live — Final Technical Walkthrough & Demonstration Guide

> **Purpose:** Preparation for the 20-minute AI Open 2026 technical walkthrough & live demonstration.  
> **Repository checkpoint:** `035b920` (M00–M26 complete locally; no public hosting provisioned yet).

---

## 1. Quick Pitch (30 Seconds)
**KrikBuzz Live** is a mobile-first, real-time cricket match centre powered by FastAPI, PostgreSQL 16, React 19, native WebSockets, and grounded AI. It combines a deterministic, immutable cricket scoring engine and an always-live looping simulator with race-free WebSocket replay, over-runs predictions, a live tie-break leaderboard, fail-closed AI chat moderation, grounded commentary/Q&A/innings summaries, optional Redis multi-instance fan-out, an installable PWA offline scorecard, opt-in Web Push alerts, and browser-native Voice Ask the Match.

---

## 2. Three-Minute Live Demo Sequence
| Time | Screen / Route | Action | Expected Result | System / Endpoint |
|---|---|---|---|---|
| 0:00–0:25 | `/` (Home) | Show shell & API status | Night Stadium UI, `API Online` chip | `GET /api/health` |
| 0:25–1:00 | `/matches` → `/matches/demo` | Open live match | Live scoreboard, `Stream Connected`, recent balls, batting/bowling scorecards, `ArrowRight` innings tab switch | `GET /api/matches/demo`, `/ws?matchId=demo&since=<seq>` |
| 1:00–1:30 | Auth modal → Predictions | Click `Sign in` → register fan → lock upcoming over | Focus trap & Escape restore; explicit `cycle` sent; `pending` badge saved (`201`) | `POST /api/auth/signup`, `POST /api/matches/demo/predictions` |
| 1:30–1:55 | Leaderboard & Fan Chat | Show `/leaderboard` & send chat message | Sequential tie-break standings; plain-text chat; honest `503` fail-closed state when unkeyed | `GET /leaderboard`, `POST /chat` |
| 1:55–2:30 | AI Match Insights | Show commentary (`Template` vs `AI`), Ask the Match (text + `Voice` button), and Innings Summary | Honest source labels; 3 factual highlights; explicit mic & TTS controls | `GET /commentary`, `POST /ask`, `GET/POST /summary` |
| 2:30–3:00 | PWA Offline & Alerts | Show `Match Alerts` card (no auto-prompt!) & toggle offline mode | `Offline snapshot (stale — not live)` banner + `Last synced` timestamp + `Disconnected` badge | `sw.js`, `offlineCache.ts`, `/api/push/config` |

---

## 3. Ten-Minute Technical Architecture Walkthrough
1. **Pure Cricket Engine (`backend/app/cricket/`):** Zero FastAPI/DB/LLM imports; `apply_delivery` returns a new immutable state. Handles wides, no-balls, byes, leg-byes, modern caught rule, run-outs (non-bowler wickets), chase targets, and JSON-serializable RNG.
2. **Always-Live `demo` Simulator (`services/simulator.py`):** Single leader via PostgreSQL session advisory lock `202612210005`. Allocates monotonic `matches.next_seq`, writes `deliveries` + `ai_commentary` placeholder (`template`) + `ws_outbox` atomically inside one `SELECT ... FOR UPDATE` transaction every `2.5s`.
3. **Transactional Outbox & WebSocket Hub (`realtime/outbox_dispatcher.py`, `realtime/hub.py`):** Outbox publishes `ball` strictly ascending per match (`202612210007`), followed by causal `prediction_settled`/`leaderboard`, `chat`, and `commentary` lanes. Each client uses a single writer task with lock-protected `REPLAYING → DRAINING → LIVE` handoff, bounded queue (`256`), and `1013` slow-client close.
4. **Ball-Only Sequence Cursor:** Only `type: "ball"` advances `matches.next_seq` and client `lastSeqRef`. Non-ball events (`chat`, `commentary`, `prediction_settled`, `leaderboard`, `ping`) never cause false gap recovery.
5. **Auth & RBAC (`core/security.py`, `api/deps.py`):** Argon2id (salted, rehashing hook), HS256 JWT (`sub`, `iat`, `exp`, `iss`, `aud`), dummy Argon2 verify on unknown emails, DB-backed role lookup on every protected request (never trusts a role claim in JWT).
6. **Predictions & Settlement (`services/predictions.py`):** Global lock order (`match → active cycle → active innings`) prevents deadlocks with the simulator. Locks on the **first committed delivery** of an over (including wide/no-ball). Exact `10` / adjacent `3` / miss `0` settled idempotently via `ON CONFLICT DO NOTHING RETURNING`.
7. **Fan Chat & Rate Limiting (`services/chat.py`):** Rolling `5 msg / 10s` per `(match_id, user_id)` using `pg_advisory_xact_lock` + PG `func.now()`. Two-short-transaction boundary checks rate limit **before** calling the LLM (`0` wasted tokens on `429`), holds **zero** DB locks over HTTP, and fails closed (`503`) on provider outage.
8. **Grounded AI Suite (`app/ai/`):**
   - **M10 Provider Abstraction:** PEP 695 generic `LLMProvider` protocol (`GroqProvider`, `GeminiProvider` w/ `x-goog-api-key` header, test-only `FakeLLMProvider` forbidden in `production`).
   - **M11 Commentary:** `6-ball / 15s` `ai_jobs` worker (`SKIP LOCKED`, `max_attempts=3 → dead_letter`) updating `ai_commentary` in place (`template → ai`) after strict grounding validation.
   - **M12 Ask the Match:** Read-only `REPEATABLE READ` evidence packet committed before LLM call + deterministic score/target/over/name/secret-leak validator.
   - **M13 Innings Summary:** Idempotent per-innings 3-highlight recap reusing M02 `CHECK` constraint + deterministic fallback.
9. **Optional Redis Scaling (`realtime/redis_bridge.py`):** Opt-in Pub/Sub bridge (`REDIS_ENABLED=false` default) solving cross-instance WS fan-out ONLY, with `origin == instance_id` self-echo suppression. All locks and durable replay remain in PostgreSQL.
10. **PWA, Push & Voice (M23–M25):** Zero-dep `manifest.webmanifest` + strict allowlist `sw.js` (never caches auth/API/WS), bounded public offline scorecard cache (`max 5` matches), VAPID-ready ownership-checked Web Push tables & safe same-origin `notificationclick`, and browser-native `SpeechRecognition`/`SpeechSynthesis` with zero persistence and full text fallback.

---

## 4. Likely Interview Questions & Crisp Answers
1. **Why not claim "exactly-once" WebSocket delivery?**  
   Networks can drop after server send and before client ACK. We implement **at-least-once recovery** (persistent `deliveries` + HWM replay + transactional `ws_outbox`) paired with **seq-based client deduplication** for effectively-once UI state.
2. **How do you prevent a race condition between historical replay and live events?**  
   Subscribe-before-replay: register the session in `REPLAYING` state *first* so live events buffer in memory, capture DB high-water mark, stream `since < seq <= hwm`, drain the buffer under `state_lock` while deduplicating, and atomically switch to `LIVE`.
3. **Why keep all locks in PostgreSQL even after adding Redis in M22?**  
   PostgreSQL already guarantees ACID durability, crash-safe session advisory locks, and `pg_advisory_xact_lock` rate limiting across multiple instances. Redis Pub/Sub is intentionally ephemeral cross-instance WS fan-out only — zero split-brain risk.
4. **What prevents deadlocks between prediction submission and simulator ticks?**  
   Both `submit_prediction` and `advance_match_delivery` acquire row locks in the exact same global order: **`match → active cycle → active innings`**.
5. **How do you stop an LLM from hallucinating cricket scores or player names?**  
   The LLM never computes math. We build a verified evidence packet from a `REPEATABLE READ` PG snapshot using our deterministic cricket engine, then run deterministic post-generation validators checking scores, targets, overs, run rates, player names, and secret leaks before displaying output.
6. **Why does chat fail closed with `503` when no LLM key is configured?**  
   A fail-open moderator would silently publish abusive text during outages. Returning `503` with zero `ws_outbox` row preserves safety and transparency.
7. **How does the frontend avoid false resyncs when chat/commentary events arrive?**  
   `seq` is strictly ball-only. `useMatchSocket` routes `chat`, `commentary`, `prediction_settled`, `leaderboard`, and `ping` to separate callbacks without touching `lastSeqRef`.
8. **Why do you use two short DB transactions around AI chat moderation?**  
   Holding PostgreSQL locks during a 5-second LLM HTTP call would exhaust the connection pool. Tx 1 enforces rate limits (`0` LLM calls on `429`), the LLM call executes lock-free, and Tx 2 re-checks the window before persisting `rejected` (no outbox) or `approved` (+ outbox).
9. **Why `--workers 1` in `backend/Dockerfile`?**  
   While the WebSocket hub runs in-memory (`REDIS_ENABLED=false`), a single worker guarantees every connected client shares the hub. Multi-instance horizontal scaling uses `docker-compose.multi.yml` + `REDIS_ENABLED=true`.
10. **What prevents the service worker from leaking another user's private data offline?**  
    `sw.js` enforces an explicit allowlist: it never caches non-`GET`, `Authorization` requests, `/api/*`, `/ws`, or cross-origin responses. Only the static shell and public `MatchDetailResponse` (capped at 5 matches in `offlineCache.ts`) are stored offline.
11. **Why is `VAPID_PRIVATE_KEY` never sent to the frontend?**  
    Only the public VAPID key is exposed via `GET /api/push/config`. The private key signs Web Push payloads server-side; subscription listings mask endpoints to `endpointHost` only.
12. **How do you handle a slow WebSocket client?**  
    Each client has a bounded `live_queue_maxsize=256` and `5s` send timeout. Overflowing consumers are closed with retryable code **`1013`** without blocking broadcast to healthy clients, and reconnect using their last processed `seq`.

---

## 5. Pre-Demo Checklist, Startup & Fallback Plans

### Startup (When Docker Desktop Is Running)
```powershell
# 1. Start PostgreSQL 16 + FastAPI backend
docker compose up -d --build
# 2. Verify liveness & readiness
Invoke-RestMethod http://localhost:8000/api/health
Invoke-RestMethod http://localhost:8000/api/health/ready
# 3. Start frontend
cd frontend; npm run dev
```

### Fallback Plans (Honest & Safe)
- **If Docker Desktop is unavailable (current local state):**
  - Run `cd frontend; npm run test:e2e` (uses real Google Chrome + built `dist/` + deterministic contract mocks) and show the captured PNG artifacts in `frontend/test-results/viewports/`.
  - Run `backend\.venv\Scripts\python.exe tests/load_test_m21.py --mode inprocess --clients 50 --balls 20` for live 50-client WS/HTTP numbers.
- **If `GROQ_API_KEY` / `GEMINI_API_KEY` are absent:** Demonstrate the intentional fail-closed **`503`** response on `/ask` and `/chat`, and the honest **`Template`** / **`Template Fallback`** labels on commentary & innings summaries.
- **If microphone / `SpeechRecognition` is unavailable:** Show the honest unsupported-browser message and complete the Ask the Match flow via text entry.

---

## 6. Evidence & Screenshot Checklist
Real Google Chrome screenshots captured in M19 (`frontend/test-results/viewports/`, gitignored):
- [x] `match-centre-360-mobile.png` (`360×800`)
- [x] `auth-modal-360-mobile.png` (`360×800`)
- [x] `match-centre-390-mobile.png` (`390×844`)
- [x] `match-centre-768-tablet.png` (`768×1024`)
- [x] `match-centre-1024-desktop-sm.png` (`1024×768`)
- [x] `match-centre-1440-desktop.png` (`1440×900`)
- [x] `auth-modal-1440-desktop.png` (`1440×900`)
- [x] `match-centre-1920-desktop-wide.png` (`1920×1080`)
- [ ] Live Docker score update, real Groq/Gemini commentary, physical device PWA install, and real push notification (pending Docker / keys / public HTTPS host).
