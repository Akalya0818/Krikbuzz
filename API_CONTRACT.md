# Krikbuzz Live — API Contract

> Non-negotiable mandatory paths and required response fields must never be renamed or broken. Additional fields may be added compatibly.

## 1. Health
- `GET /api/health` → `200 OK`
```json
{ "status": "ok" }
```

## 2. Authentication
- `POST /api/auth/signup`
```json
{ "email": "fan@example.com", "password": "example-password", "name": "Cricket Fan" }
```
- `POST /api/auth/login`
```json
{ "email": "fan@example.com", "password": "example-password" }
```
- Both return **`200 OK`**:
```json
{ "token": "<jwt>", "user": { "id": "...", "email": "...", "name": "...", "role": "fan" } }
```
- Request models use `extra="forbid"` (unknown fields such as client-supplied `role` are rejected with HTTP **`422`**). Public signup always creates `role="fan"`.
- Duplicate signup (exact, mixed-case, whitespace, or concurrent) returns HTTP **`409`**.
- Invalid login credentials (unknown email or wrong password) return identical generic HTTP **`401`** with `WWW-Authenticate: Bearer`.
- Protected endpoints require header: `Authorization: Bearer <token>`. Missing/invalid/expired tokens return HTTP **`401`** (`WWW-Authenticate: Bearer`); non-admin hitting admin routes returns HTTP **`403`**.
- Helper endpoint: `GET /api/auth/me` (Bearer required) → `200 OK` returning `{ "id", "email", "name", "role" }`.

## 3. Matches & Replay (Public Read Endpoints)
- `GET /api/matches` → `200 OK` returning `{"matches": [...]}` from one read-only `REPEATABLE READ` snapshot (always includes `demo`, with `id`, `title`, `status`, `oversPerInnings`, `teamA`, `teamB`, `cycle`, `innings`, `lastSeq` = `next_seq - 1`, `battingTeam`, `bowlingTeam`, `scoreboard`).
- `GET /api/matches/:id` → `200 OK` (`404` unknown) returning active cycle, innings array (distinguishing `in_progress` vs `completed`), batting & bowling scorecards, `target`, `currentOverDeliveries` (includes illegal deliveries), and `latestCompletedCycle`.
- `GET /api/matches/:id/balls?since=<seq>` → `200 OK` (`404` unknown, `422` negative/non-integer/BIGINT-overflow `since`; defaults to `0`):
```json
{ "balls": [ { "type": "ball", "seq": 1, "...": "..." } ] }
```
  - Captures explicit high-water mark (`COALESCE(MAX(seq), 0)`) inside a read-only `REPEATABLE READ` snapshot; returns strictly ascending `since < seq <= hwm` across innings & cycles.
  - Streams valid `application/json` in bounded keyset chunks (`250` rows/chunk); empty tail returns exact `{"balls":[]}`.
  - Missing commentary returns `"commentary": null` without skipping deliveries; template commentary is strictly labeled `"source": "template"`.
  - Uses canonical ball event shape shared with M05 `ws_outbox` and M07 WebSockets (`batterId`/`batter`, `nonStrikerId`/`nonStriker`, `bowlerId`/`bowler`, `scoreboard`, `createdAt` UTC ISO-8601).

## 4. WebSocket
- Endpoint: `/ws?matchId=<id>&since=<seq>`
- Mandatory ball event shape:
```json
{ "type": "ball", "seq": 1 }
```
- Extended superset fields permitted (e.g., `matchId`, `cycle`, `innings`, `over`, `ballInOver`, `data`).
- Separate AI commentary update event:
```json
{ "type": "commentary", "seq": 1, "source": "ai", "text": "..." }
```
(`source` is strictly `"template"` for pending placeholder or `"ai"` for validated LLM output.)
- Additional event types: `chat`, `leaderboard`, `prediction_settled`, `innings_summary`, `ping`.
- **Delivery guarantee:** At-least-once recovery + sequence-based deduplication (`effectively-once` ordered client processing).
- **Validation & close codes:** `matchId` required and must exist; `since` defaults to `0` (`0..BIGINT max`); unauthorized browser `Origin` or invalid params close with **`1008`**; slow consumer / live queue overflow closes with **`1013`**; server shutdown closes with **`1001`**. Non-browser clients omitting `Origin` are allowed.
- **Heartbeats:** Server sends `{"type": "ping", "ts": "<utc-iso>"}` when idle (`15s`); clients do not need a custom pong to continue receiving balls.
- **Observability helper:** `GET /api/health/realtime` (separate from exact `GET /api/health` → `{"status":"ok"}`) reports `activeConnections`, `slowClientCloses`, `unpublishedBallBacklog`, `poisonEvents`, `outboxIsLeader`, `simulatorIsLeader`, `commentaryIsLeader`.

### 4b. Live Commentary History (Public Read Endpoint)
- `GET /api/matches/:id/commentary?limit=50` (Public; `404` unknown match; `422` `limit < 1` or `> 200`; `Cache-Control: no-store`)
  - Returns `{"matchId": "...", "commentary": [{"seq", "text", "source": "template"|"ai", "model", "createdAt", "updatedAt"}]}` in ascending `seq` order (latest `limit` reversed).
  - Clearly distinguishes deterministic factual fallback (`source: "template"`, `model: null`) from grounded validated AI output (`source: "ai"`, `model: "<model>"`).
  - WebSocket commentary update event: `{"type": "commentary", "v": 1, "matchId": "...", "seq": <int>, "source": "ai", "model": "...", "text": "...", "createdAt": "..."}` (never mutates `last_sent_seq`).

## 5. Predictions & Leaderboard
- `POST /api/matches/:id/predictions` (Bearer auth required; `401` with `WWW-Authenticate: Bearer` if missing/invalid)
```json
{ "innings": 1, "over": 3, "bucket": "6-10", "cycle": 1 }
```
  - Strict `extra="forbid"`. Required: `innings` (`1` | `2`), `over` (1-indexed `1..overs_per_innings`), `bucket` (`"0-5"` | `"6-10"` | `"11+"`).
  - **Optional field:** `cycle` (`>= 1`). First-party frontend **must always send `cycle`**.
  - **Legacy client ambiguity (when `cycle` is omitted):** Mapped to whichever `match_cycle` is active when the backend acquires the transaction lock. If a cycle rolls over mid-flight, a legacy request without `cycle` can bind to the new cycle unless rejected by over/innings lock rules.
  - Status codes: **`201 Created`** on success; **`404`** unknown match; **`422`** invalid structural input/extra field/out-of-range over; **`409 Conflict`** stale/future `cycle`, inactive innings, duplicate `(user_id, innings_id, over_no)`, or already-started over (including wide or no-ball first delivery!).
- `GET /api/matches/:id/leaderboard` (Public; `404` unknown match)
  - Returns `{"matchId", "rankingMode": "sequential_tiebreak", "entries": [...]}` with `rank`, `userId`, `name`, `totalPoints`, `exactHits`, `adjacentHits`, `settledCount`, `cyclePoints`, `lastSettledAt`.
  - Settled predictions only; sequential deterministic tie-break: `total_points DESC, exact_hits DESC, last_settled_at ASC, user_id ASC`. Zero private fields (no email/password_hash).
- `GET /api/matches/:id/predictions/me` (Bearer auth required; `401` if unauth, `404` unknown match)
  - Returns ONLY the authenticated user's predictions (`cycle`, `innings`, `over`, `bucket`, `status`, `actualRuns`, `actualBucket`, `points`, `createdAt`, `settledAt`).

## 6. Fan Chat
- `POST /api/matches/:id/chat` (Bearer auth required; `401` with `WWW-Authenticate: Bearer` if missing/invalid)
```json
{ "text": "What a beautiful shot!" }
```
  - Strict `extra="forbid"`. Trims leading/trailing whitespace, `1..500` chars, rejects null bytes and invalid C0/C1/DEL control characters (allows normal Unicode/emoji/`\n`/`\t`).
  - Returns **`201 Created`** with `{ "id", "matchId", "userId", "name", "text", "createdAt" }` (no email/password/token).
  - Rate limit: **5 messages / 10 seconds** rolling window per authenticated user per match → **HTTP `429`** with `Retry-After` header (PostgreSQL advisory-lock + `func.now()` backed).
  - Unknown match → **`404`**. Invalid/empty/oversized/control-char/extra-field payload → **`422`**.
  - **Module 10 fail-closed AI moderation:** Messages are moderated via `LLMProvider` (Groq/Gemini abstraction, strict JSON + Pydantic `ModerationOutput`, timeouts, bounded retries) **before** creating any publishable outbox row:
    - Clean → persisted `moderation_status='approved'`, inserted into `ws_outbox`, broadcast on WS, returns **`201`**.
    - Abusive/harassing/threatening/slur/spam → persisted `moderation_status='rejected'`, **zero `ws_outbox` row**, never broadcast, hidden from history, returns **`422`**.
    - Provider timeout, outage, missing API key, malformed JSON, or invalid schema → **fail closed**, writes **zero** DB/outbox rows, returns **`503`**.
    - Rate limit (`429`) is checked **before** calling the LLM to avoid wasting tokens.
- `GET /api/matches/:id/chat?limit=50` (Public; `404` unknown match; `Cache-Control: no-store`)
  - `limit`: integer `1..200` (default `50`; out-of-range returns `422`).
  - Returns `{"matchId": "...", "messages": [...]}` — latest `limit` non-rejected messages reversed into **ascending chronological order**; zero private fields.
- **WebSocket event (`type: "chat"`):**
```json
{
  "type": "chat",
  "message": { "id": "...", "matchId": "...", "userId": "...", "name": "...", "text": "...", "createdAt": "..." }
}
```
  - Published via dedicated outbox lane (`seq=NULL`, `idempotency_key="chat:{msg_id}"`); never mutates `ClientSession.last_sent_seq` and never delays ball head-of-line delivery.

## 7. Ask the Match
- `POST /api/matches/:id/ask` (Public to preserve mandatory automated evaluation contract; `404` unknown match, `422` empty/whitespace/`>300`/control-char/extra field, `503` provider timeout/outage/missing key/malformed JSON)
```json
{ "question": "Who is the top scorer?" }
```
- Response (`200 OK`):
```json
{
  "answer": "...",
  "verified": true,
  "supported": true,
  "evidence": {
    "matchId": "demo",
    "cycle": 1,
    "currentScore": { "...": "..." },
    "partnership": { "batters": ["..."], "runs": 4, "balls": 2 },
    "topBatter": { "...": "..." },
    "topBowler": { "...": "..." },
    "innings": [ "..." ],
    "recentDeliveries": [ "..." ],
    "latestCompletedCycle": { "...": "..." }
  }
}
```
  - Read-only `REPEATABLE READ` snapshot closed **before** invoking M10's `LLMProvider`.
  - Deterministic validator rejects wrong scores, targets, overs, unsupported stats, invented players, or prompt/secret leaks (`verified: false`, safe fallback `answer`). Unavailable facts return `supported: false`.

### 7b. AI Innings Summary (Public)
- `GET /api/matches/:id/summaries` → `200 OK` (lists persisted summaries for the latest cycles; zero LLM calls).
- `GET /api/matches/:id/innings/:innings_no/summary?cycle=<n>` → `200 OK` (persisted summary, zero LLM calls), `404` unknown or not yet generated, `409` innings still `in_progress`.
- `POST /api/matches/:id/innings/:innings_no/summary` (optional JSON body `{"cycle": <int>}`, `extra="forbid"`) → `200 OK` (idempotent; repeat or concurrent requests share the same persisted row with `0` duplicate LLM calls).
  - Response includes **exactly 3** grounded `highlights`, `source` (`"ai"` | `"template"`), `model`, `cached`, `fallbackReason`, `overview`, `battingAnalysis`, `bowlingAnalysis`, `progression` (`phases`: powerplay/middle/death, `overByOver`, `fallOfWickets`), `turningPoints`, and `assessment`.
  - Hallucinated LLM output or provider outage falls back cleanly to verified deterministic `source: "template"` (`model: null`).

## 8. Administrator
- `POST /api/matches/:id/simulate` (Admin JWT required)
  - `401` unauthenticated/invalid token (`WWW-Authenticate: Bearer`)
  - `403` authenticated non-admin (`fan`)
  - `404` unknown match ID
  - `200` returns the committed deterministic ball event (`{"type": "ball", "v": 1, "seq": <int>, ...}`)
  - Ignores/does not accept arbitrary ball outcomes from public callers; shares the exact same `SELECT ... FOR UPDATE` transactional `advance_match_delivery` service used by the background simulator.
  - Internal unexpected errors return generic HTTP `500` without exposing DB/stack details.
