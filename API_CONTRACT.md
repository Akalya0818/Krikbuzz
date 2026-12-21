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
- **Observability helper:** `GET /api/health/realtime` (separate from exact `GET /api/health` → `{"status":"ok"}`) reports `activeConnections`, `slowClientCloses`, `unpublishedBallBacklog`, `poisonEvents`, `outboxIsLeader`, `simulatorIsLeader`.

## 5. Predictions & Leaderboard
- `POST /api/matches/:id/predictions` (Auth required)
```json
{ "innings": 1, "over": 3, "bucket": "6-10", "cycle": 1 }
```
  - Required fields: `innings` (`1` or `2`), `over` (1-indexed `>= 1`), `bucket` (`"0-5"` | `"6-10"` | `"11+"`).
  - **Optional field:** `cycle` (integer). The first-party frontend **must always send `cycle`** to eliminate rollover ambiguity.
  - **Legacy client ambiguity (when `cycle` is omitted):** The backend maps `{ innings, over }` to whichever `match_cycle` is active when the transaction lock is acquired. If a cycle rolls over between when the client rendered the UI and when the request commits, the prediction may bind to the new cycle unless rejected by over/innings lock rules.
  - Responses: `201 Created` on success; `409 Conflict` for duplicate prediction, stale `cycle`, completed innings, or already-started over (including illegal first delivery); `422` for invalid bucket/input.
- `GET /api/matches/:id/leaderboard` — Returns ranked users with cumulative points across cycles (plus optional cycle breakdown). Tie-break: `total_points DESC, exact_hits DESC, last_settled_at ASC NULLS LAST, user_id ASC`.

## 6. Fan Chat
- `POST /api/matches/:id/chat` (Auth required)
```json
{ "text": "What a beautiful shot!" }
```
  - Rate limit: **5 messages / 10 seconds** per fan per match → **HTTP `429`**.
  - Abusive content (AI moderation) → **HTTP `422`**.
  - Moderation unavailable → fail closed (**HTTP `503`**); never broadcast unmoderated text.

## 7. Ask the Match
- `POST /api/matches/:id/ask`
```json
{ "question": "Who is the top scorer?" }
```
- Response:
```json
{ "answer": "..." }
```
  - Grounded strictly in typed read-only retrieval tools + evidence packet + output validation. Refuses unsupported/unrelated/injected queries safely.

## 8. Administrator
- `POST /api/matches/:id/simulate` (Admin JWT required)
  - `401` unauthenticated/invalid token (`WWW-Authenticate: Bearer`)
  - `403` authenticated non-admin (`fan`)
  - `404` unknown match ID
  - `200` returns the committed deterministic ball event (`{"type": "ball", "v": 1, "seq": <int>, ...}`)
  - Ignores/does not accept arbitrary ball outcomes from public callers; shares the exact same `SELECT ... FOR UPDATE` transactional `advance_match_delivery` service used by the background simulator.
  - Internal unexpected errors return generic HTTP `500` without exposing DB/stack details.
