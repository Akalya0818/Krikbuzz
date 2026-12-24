# Module 11 — AI Live Commentary

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 22, 2026  

## 1. Objective
Implement grounded, context-aware, non-blocking AI live cricket commentary using the existing M10 `LLMProvider` abstraction, M02 `ai_jobs`/`ai_commentary` tables, deterministic fallback commentary, strict factual-grounding validation, a dedicated Phase 4 outbox lane, and a public commentary history endpoint.

## 2. Database Schema Changes
- **None (zero Alembic migration required).** Verified live `ai_commentary` (`UNIQUE(delivery_id)`, `UNIQUE(match_id, seq)`, `source IN ('template','ai')`, `ai` requires non-null `model`) and `ai_jobs` (`kind IN ('commentary_batch','innings_summary')`, unique `idempotency_key`, partial index `ix_ai_jobs_pending_poll`, `attempts <= max_attempts`) via `psql \d`.

## 3. Files Created & Modified
- **Created:** `backend/app/ai/commentary.py`, `backend/app/schemas/commentary.py`, `backend/app/services/commentary.py`, `backend/app/api/commentary.py`, `backend/tests/test_ai_commentary.py`, `docs/modules/module-11.md`
- **Modified:** `backend/app/realtime/outbox_dispatcher.py`, `backend/app/core/config.py`, `backend/app/main.py`, `.env.example`, `docker-compose.yml`, `API_CONTRACT.md`, `ARCHITECTURE.md`, `DEPLOYMENT.md`, `SECURITY.md`, `REQUIREMENTS_TRACEABILITY.md`, `PROGRESS.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/modules/module-10.md`

## 4. Architecture, Context Construction & Event Flow
```
Simulator / Admin /simulate
  └─ Tx commits Delivery + AICommentary(source='template', model=NULL) + WSOutbox('ball')  [never awaits LLM]

CommentaryWorker (single leader via PG advisory lock 202612210011; COMMENTARY_WORKER_ENABLED)
  ├─ Enqueues idempotent ai_jobs (kind='commentary_batch', key='commentary_batch:{match}:{first}-{last}')
  │    flushes at 6 balls OR 15s max age
  ├─ Tx 1 (claim): SELECT ... FOR UPDATE SKIP LOCKED -> status='processing', attempts += 1 -> COMMIT
  ├─ Outside DB tx: load bounded BallContextPacket list -> LLMProvider.generate_structured(CommentaryBatchOutput)
  ├─ Per-ball factual grounding validation:
  │    ├─ Valid  -> UPDATE ai_commentary SET source='ai', model=..., text=... WHERE source='template'
  │    │            + INSERT ws_outbox('commentary', seq=seq, key='commentary:{match}:{seq}')
  │    └─ Invalid/hallucinated -> REJECT, keep factual source='template' (never mislabeled 'ai')
  └─ On LLM error -> status='failed' with exponential backoff (max 3 attempts -> 'dead_letter'), template intact

BallOutboxDispatcher Phase 4 ('commentary' lane, id ASC)
  └─ Broadcasts {"type":"commentary","v":1,"matchId":...,"seq":...,"source":"ai","model":...,"text":...}
     Never mutates ClientSession.last_sent_seq; poison halts ONLY commentary lane.
```

## 5. Factual Grounding Guardrails
`validate_commentary_grounding(text, ctx, squad_names=...)` deterministically rejects:
- Hallucinated sixes (`runsBatter != 6`) or boundaries/fours (`runsBatter < 4 and totalRuns < 4`).
- Hallucinated wickets (`not isWicket`) or wrong dismissal types (e.g., `"bowled"` on a `"run_out"`).
- Hallucinated extras (`no_ball`, `wide`, `bye`, `leg_bye`).
- Hallucinated scores (`X/Y` != `postRuns/postWickets`), overs, or run counts.
- Uninvolved squad players or invented capitalized names (e.g., `"Virat Kohli"`).
- Empty/oversized text or control characters.

## 6. API Contract
- `GET /api/matches/{match_id}/commentary?limit=50` (Public; `1..200`, `404` unknown match, `422` out-of-range `limit`, `Cache-Control: no-store`).
- Returns ascending `seq` order, clearly exposing `source: "template" | "ai"` and `model: null | "<model>"`.

## 7. Exact Verification Results
- **`ruff check app tests alembic/env.py`:** `All checks passed!`
- **`pytest -v` (full live PostgreSQL 16 suite):** **`64 passed, 0 skipped, 1 Starlette deprecation warning` in `33.16s`**
  - `test_deterministic_fallback_all_delivery_types` (dot, 1, 4, 6, wide, no-ball, bye, leg-bye, run_out) PASSED
  - `test_grounding_validator_blocks_hallucinations` (12 hallucinations + wrong dismissal type) PASSED
  - `test_batch_enqueue_idempotency_upgrade_hallucination_and_ws` (6 varied balls, idempotent enqueue, seq 1..5 upgraded to `ai`, seq 6 hallucinated `"Virat Kohli"` kept `template`, API ascending `seq`, WS commentary lane leaves `last_sent_seq == 6`) PASSED
  - `test_retries_dead_letter_poison_isolation_and_worker_leadership` (3 timeout retries → `dead_letter`, template intact, poison commentary row does not block `ball seq=1`, single-leader advisory lock) PASSED
- **Live Docker Rebuild (`COMMENTARY_WORKER_ENABLED=false` while unkeyed):**
  - `krikbuzz-backend`: healthy in **`5s`**, **`71.93 MiB`** RAM (`1.92%`)
  - `krikbuzz-postgres`: **`67.71 MiB`** RAM (`1.80%`)
  - `/api/health`: `200` (`67.6 ms`) `{"status":"ok"}`
  - `/api/health/realtime`: `unpublishedBallBacklog: 0`, `poisonEvents: 0`, `outboxIsLeader: true`, `simulatorIsLeader: true`, `commentaryIsLeader: false`
  - `GET /api/matches/demo/commentary?limit=10`: `200` (**`12.6 ms`**), `seqs=2152..2161`, ascending, honest `source="template", model=null`
  - Validation checks: unknown match `404`, `limit=0` `422`
  - Live WS ball cadence check: `seqs=[2162, 2163]`, **`inter_ball_gap=2.484s`** (zero delay)

## 8. Known Limitations
- `COMMENTARY_WORKER_ENABLED` defaults to `false` in `docker-compose.yml` until the user provides a live `GROQ_API_KEY` or `GEMINI_API_KEY` (preventing retry churn to `dead_letter`). All worker/LLM upgrade/grounding/retry behaviors are verified on live PostgreSQL 16 via `FakeLLMProvider`.
- Regex-based grounding catches explicit fabricated names/scores/outcomes reliably, though subtle semantic nuance beyond structured entities still depends on prompt discipline and live model evaluation (pending API keys).
- Fly.io production connection budget updated in `DEPLOYMENT.md`: `6 + 6 + 3 = 15 < 20` when commentary worker is enabled.
- Ask the Match (M12), innings summaries (M13), and frontend UI (M14–M17) remain deferred.
