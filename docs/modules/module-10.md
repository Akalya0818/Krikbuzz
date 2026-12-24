# Module 10 — LLM Abstraction & AI Moderation

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 22, 2026  

## 1. Objective
Implement a provider-agnostic LLM abstraction supporting Google Gemini and Groq (plus a test-only deterministic fake provider), structured JSON/Pydantic validation with strict timeouts and bounded retries, and **fail-closed AI moderation** integrated cleanly into Module 09's persistent fan chat pipeline without holding database locks during external HTTP calls.

## 2. Files Created & Modified
- **Created:** `backend/app/ai/__init__.py`, `backend/app/ai/provider.py`, `backend/app/ai/moderation.py`, `backend/tests/test_ai_moderation.py`, `backend/tests/benchmark_llm_moderation.py`, `docs/modules/module-10.md`
- **Modified:** `backend/app/core/config.py`, `backend/app/services/chat.py`, `backend/app/api/chat.py`, `backend/app/main.py`, `backend/tests/test_chat.py`, `.env.example`, `docker-compose.yml`, `ARCHITECTURE.md`, `API_CONTRACT.md`, `SECURITY.md`, `REQUIREMENTS_TRACEABILITY.md`, `PROGRESS.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/modules/module-09.md`
- **Database Schema / Dependencies:** Zero Alembic migrations and zero new Python packages (reuses pinned `httpx==0.28.1`).

## 3. Architecture & Two-Short-Transaction Flow
```
POST /api/matches/{id}/chat
  ├─ Tx 1 (~1ms): verify match (404) + pg_advisory_xact_lock(match,user) + 5/10s check (429, 0 LLM calls) -> COMMIT/unlock
  ├─ External LLM Moderation (outside DB lock, strict timeout + bounded retry):
  │    ├─ Timeout / outage / missing key / malformed JSON / invalid Pydantic -> HTTP 503 (0 DB rows, 0 outbox)
  │    └─ Structured ModerationOutput (approved|rejected)
  └─ Tx 2 (~2ms): re-acquire pg_advisory_xact_lock + re-check 5/10s limit:
       ├─ rejected -> INSERT chat_messages(moderation_status='rejected') [NO ws_outbox] -> COMMIT -> HTTP 422
       └─ approved -> INSERT chat_messages('approved') + ws_outbox('chat', seq=NULL) -> COMMIT -> notify() -> HTTP 201
```
Holding zero PostgreSQL locks/connections during LLM HTTP latency protects Fly.io's 20-connection database budget and prevents slow AI responses from stalling other users.

## 4. Provider Integration & Live Benchmark Status
- **Adapters:**
  - `GroqProvider` (`https://api.groq.com/openai/v1/chat/completions`, `Authorization: Bearer <key>`, `response_format={"type":"json_object"}`, default model `openai/gpt-oss-20b`).
  - `GeminiProvider` (`https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`, **`x-goog-api-key` header — never URL query string**, `responseMimeType="application/json"`, optional `thinkingConfig`, default model `gemini-2.5-flash-lite`).
  - `FakeLLMProvider` (deterministic offline testing & fault injection; **forbidden in `production`** by `Settings` validation).
- **Retry policy:** Retries only transient `TimeoutException`, network `HTTPError`, HTTP `429`, and HTTP `5xx` up to `LLM_MAX_RETRIES` (default `1`, bounded backoff `0.15s`–`0.6s`). Fails fast on `400`/`401`/`403`, malformed JSON, and invalid Pydantic output.
- **Live provider benchmark status:** **`PENDING`** — neither `GROQ_API_KEY` nor `GEMINI_API_KEY` was configured in the local environment or `.env`. Ready-to-run benchmark script: `backend/tests/benchmark_llm_moderation.py` (prints `NO_KEYS_CONFIGURED` cleanly without keys). All adapter tests in M10 ran offline via `httpx.MockTransport` and `FakeLLMProvider`; **zero live benchmark numbers were fabricated**.

## 5. Exact Verification Results
- **`ruff check app tests alembic/env.py`:** `All checks passed!`
- **`pytest -v` (full live PostgreSQL 16 suite):** **`60 passed, 0 skipped, 1 Starlette deprecation warning` in `32.71s`**
  - `test_production_forbids_fake_llm_provider` PASSED
  - `test_moderation_output_schema_consistency` PASSED
  - `test_groq_and_gemini_adapters_with_mock_transport` (headers, zero key in URL, transient `503` retry, token usage, timeout, missing key, malformed JSON, invalid schema) PASSED
  - `test_missing_api_key_fails_closed_503` (0 `chat_messages`, 0 `ws_outbox`) PASSED
  - `test_clean_approved_abusive_rejected_faults_503_and_rate_limit_skips_llm` (clean `201` + WS, abusive `422` + persisted `rejected` + 0 outbox + 0 WS + hidden from history, all 4 faults → `503` + 0 DB rows, 6th request → `429` with `fake.call_count` unchanged) PASSED
  - All 55 prior M01–M09 tests (incl. mixed `ball → chat → ball → prediction_settled → leaderboard` ordering) PASSED
- **Live Docker Rebuild (`LLM_PROVIDER=groq`, no key configured):**
  - `krikbuzz-backend`: healthy in **`5s`**, **`71.76 MiB`** RAM (`1.91%`)
  - `krikbuzz-postgres`: **`65.57 MiB`** RAM (`1.75%`)
  - `/api/health`: `200` (`56.4 ms`) `{"status": "ok"}`
  - `/api/health/realtime`: `unpublishedBallBacklog: 0`, `poisonEvents: 0`, `outboxIsLeader: true`, `simulatorIsLeader: true`
  - Live `POST /api/matches/demo/chat` without key: **`503` (`13.8 ms`)** `{"detail":"Chat moderation is temporarily unavailable. Please try again."}`, `chat_messages_count=0`, zero unmoderated WS chat emitted, live ball `seq=1947` delivered cleanly.
- **Benchmark CLI dry check:** `NO_KEYS_CONFIGURED: Set GROQ_API_KEY and/or GEMINI_API_KEY to benchmark live.`

## 6. Security Verification
- Gemini key sent via `x-goog-api-key` header (asserted absent from URL).
- Groq/Gemini keys never logged or returned in HTTP/exception messages.
- `LLM_PROVIDER=fake` rejected in `production`.
- Untrusted user text JSON-serialized (`{"message": "..."}`) with explicit system instruction ignoring embedded directives.
- Missing keys and all provider errors fail closed (`503`).
- Rejected abusive attempts count toward the 5/10s rate limit to prevent token-burn spam.

## 7. Known Limitations
- Live Gemini vs Groq benchmark (accuracy, real latency, reasoning token overhead, final provider lock) awaits user-supplied local API keys.
- One harmless `starlette.testclient` `anyio.abc.BlockingPortal` deprecation warning remains in pytest.
- M11 (AI ball commentary), M12 (Ask the Match), M13 (innings summaries), and frontend UI remain deferred.
