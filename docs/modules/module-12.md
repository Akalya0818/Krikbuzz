# Module 12 — Grounded Ask the Match

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 22, 2026  

## 1. Objective
Implement a grounded natural-language Q&A endpoint (`POST /api/matches/{match_id}/ask`) backed strictly by authoritative PostgreSQL match data, M04 deterministic cricket calculations, M10's `LLMProvider` abstraction, bounded evidence packets, and deterministic post-generation validation.

## 2. Files Created & Modified
- **Created:** `backend/app/schemas/ask.py`, `backend/app/ai/ask.py`, `backend/app/services/ask.py`, `backend/app/api/ask.py`, `backend/tests/test_ask.py`, `docs/modules/module-12.md`
- **Modified:** `backend/app/main.py`, `API_CONTRACT.md`, `ARCHITECTURE.md`, `SECURITY.md`, `REQUIREMENTS_TRACEABILITY.md`, `PROGRESS.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/modules/module-11.md`
- **Database Schema / Dependencies:** Zero Alembic migrations and zero new packages.

## 3. Architecture & Retrieval Flow
```
POST /api/matches/{match_id}/ask  {"question": "..."}
  ├─ Strict Pydantic validation (extra="forbid", trimmed 1..300 chars, no null/control chars -> 422)
  ├─ Short REPEATABLE READ READ ONLY snapshot (~10 queries, committed/closed BEFORE LLM call):
  │    - Match metadata, active cycle, latest completed cycle result
  │    - All active-cycle innings (completed + in-progress), reusing M04 _reconstruct_active_innings
  │    - Batting/bowling scorecards, top batter/bowler, partnership, fall of wickets
  │    - Deterministic target, runsRemaining, ballsRemaining, requiredRunRate
  │    - Recent overs (<=6) & recent deliveries (<=12)
  ├─ External LLM call via M10 LLMProvider (timeout + bounded retry; missing key/fault -> HTTP 503)
  ├─ Deterministic validation (validate_ask_answer):
  │    - supported=false -> return honest unavailable answer (verified=true, supported=false)
  │    - Failed validation (bad score/target/over/stat/player/secret leak) -> verified=false safe fallback
  │    - Verified -> HTTP 200 {"answer", "verified": true, "supported": true, "evidence": {...}}
```

## 4. API Contract & Auth Decision
- `POST /api/matches/{match_id}/ask` stays **public** to match the mandatory competition API contract (`{"question": "..."}` → `{"answer": "..."}` for automated evaluators).
- Request: `{"question": "Who is the top scorer?"}`.
- Response (`200`): `{"answer": "...", "verified": bool, "supported": bool, "evidence": {...}}` (mandatory top-level `answer` preserved!).
- Status codes: `404` unknown match, `422` invalid/empty/oversized/control-char/extra field, `503` provider timeout/outage/missing key/malformed JSON (never leaks API keys, provider names, or raw stack traces).

## 5. Grounding & Hallucination Prevention
`validate_ask_answer` deterministically rejects:
- Scores (`R/W`) not matching innings totals or fall-of-wickets entries.
- Targets (`target of N`) not matching authoritative innings target.
- Overs (`O.B`) not matching actual overs (while permitting verified decimal rates in `rate`/`rrr`/`sr`/`rpo`/`per over` contexts — real bug caught & fixed during M12 testing!).
- Numeric stats (`N runs|wickets|balls|fours|sixes|rpo`) absent from the evidence packet's numeric set.
- Unknown capitalized player/proper names not in match players, teams, or safe cricket phrases.
- Prompt/secret leaks (`system prompt`, `api_key`, `groq_api_key`, `gemini_api_key`, `jwt_secret`).
- Untrusted questions are wrapped in JSON (`{"question": ..., "evidence": ...}`) with explicit system instructions ignoring embedded directives.

## 6. Exact Verification Results
- **`ruff check app tests alembic/env.py`:** `All checks passed!`
- **`pytest -v` (full live PostgreSQL 16 suite):** **`67 passed, 0 skipped, 1 Starlette deprecation warning` in `35.03s`**
  - `test_ask_request_and_validator_pure` (validation + 6 hallucination/leak classes) PASSED
  - `test_validation_unknown_match_and_missing_key_503` (`404`, `422`, fail-closed `503` with zero secret leak) PASSED
  - `test_grounded_questions_evidence_hallucination_faults_and_queries` (current score, required run rate `6.0`, partnership `4 off 2`, previous innings `13/1`, unavailable toss/weather `supported=false`, hallucinated score `215/4` & `"Virat Kohli"` rejected `verified=false`, timeout/malformed JSON → `503`, 5 concurrent requests → `5x200`, `<= 20` SQL queries) PASSED
- **Live Docker Rebuild (`LLM_PROVIDER=groq`, unkeyed):**
  - `krikbuzz-backend`: healthy in **`5s`**, **`70.41 MiB`** RAM (`1.88%`)
  - `krikbuzz-postgres`: **`71.02 MiB`** RAM (`1.89%`)
  - `/api/health`: `200` (`27.5 ms`)
  - `/api/health/realtime`: `unpublishedBallBacklog: 0`, `poisonEvents: 0`, `outboxIsLeader: true`, `simulatorIsLeader: true`, `commentaryIsLeader: false`
  - Live HTTP checks: unknown `404`, blank `422`, unkeyed fail-closed **`503` (`14.6 ms`)** `{"detail":"Match Q&A is temporarily unavailable. Please try again."}`
  - Live `demo` evidence retrieval (`cycle=33, seq=2318`): **`74.0 ms`**, **`10` SQL queries**, **`1,084` bytes**, **`26` allowed names**.

## 7. Known Limitations
- Default running Docker container has no `GROQ_API_KEY` or `GEMINI_API_KEY`, so `/ask` intentionally returns `503` until live credentials are supplied.
- Live Gemini vs Groq benchmark remains pending local API keys.
- Historical questions outside the active cycle (beyond `latestCompletedCycle`) are intentionally bounded to avoid scanning unbounded history.
- Innings summaries (M13), frontend UI (M14–M17), voice AI (M25), and public hosting remain deferred.
