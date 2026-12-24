# Krikbuzz Live — Requirements Traceability Matrix

Status values: `NOT_STARTED` | `IN_PROGRESS` | `PASS` | `FAIL` | `BLOCKED` | `DEFERRED_BONUS`

## Mandatory Competition Requirements

| Req ID | Requirement | Module | Source Files | Automated Test | Local Verification | Public Verification | Status |
|---|---|---|---|---|---|---|---|
| `REQ-HEALTH` | `GET /api/health` returns `{"status":"ok"}` | M01, M06 | `backend/app/main.py` | `backend/tests/test_health.py` | `PASS` (HTTP 200 `{"status":"ok"}`) | — | `PASS` (local) |
| `REQ-AUTH-SIGNUP` | `POST /api/auth/signup` creates user, unique normalized email, Argon2id hash, returns `{token, user}` | M03 | `backend/app/api/auth.py`, `core/security.py`, `schemas/auth.py` | `backend/tests/test_auth.py` | `PASS` (HTTP 200, 409 dup, 422 extra) | — | `PASS` (local) |
| `REQ-AUTH-LOGIN` | `POST /api/auth/login` verifies credentials (dummy Argon2 timing guard), returns `{token, user}` | M03 | `backend/app/api/auth.py`, `core/security.py` | `backend/tests/test_auth.py` | `PASS` (HTTP 200, generic 401) | — | `PASS` (local) |
| `REQ-AUTH-RBAC` | Bearer JWT auth + DB-backed role checks; admin-only `POST /api/matches/:id/simulate` | M03, M05 | `backend/app/api/deps.py`, `api/matches.py`, `services/bootstrap.py` | `test_auth.py`, `test_simulator.py` | `PASS` (401/403/404/200 live verified) | — | `PASS` (local) |
| `REQ-CRICKET-RULES` | Deterministic runs, wickets, legal balls, wides, no-balls, byes/leg-byes, overs (`4.2`), strike rotation, totals, RR | M04 | `backend/app/cricket/rules.py`, `generator.py` | `backend/tests/test_cricket_engine.py` | `PASS` (10/10 tests, 600-ball invariants, seed repeat) | — | `PASS` (local) |
| `REQ-CRICKET-TX` | Transactional scoreboard/delivery writes; no division by zero; no LLM math | M04, M05 | `backend/app/cricket/rules.py`, `services/match_service.py` | `test_cricket_engine.py`, `test_simulator.py` | `PASS` (atomic rollback, hierarchy check, no LLM) | — | `PASS` (local) |
| `REQ-SIM-LIVE` | Always-live `demo` match, 2.5s cadence (<=3s incl. transitions), loops continuously, monotonic `seq` | M05 | `backend/app/services/match_seed.py`, `match_service.py`, `simulator.py` | `backend/tests/test_simulator.py` | `PASS` (live cadence measured in M05 doc) | — | `PASS` (local) |
| `REQ-SIM-RECOVER` | Restart recovery, single authoritative simulator (advisory lock), no conflict with `/simulate` | M05 | `backend/app/services/simulator.py`, `match_service.py` | `backend/tests/test_simulator.py` | `PASS` (advisory lock + concurrent admin + recovery) | — | `PASS` (local) |
| `REQ-MATCH-API` | `GET /api/matches` and `GET /api/matches/:id/balls?since=<seq>` ascending `{balls: []}` | M06 | `backend/app/services/events.py`, `match_queries.py`, `api/matches.py`, `schemas/matches.py` | `backend/tests/test_match_apis.py` | `PASS` (HWM stream, RO snapshot, outbox parity) | — | `PASS` (local) |
| `REQ-WS-ENDPOINT` | `/ws?matchId=<id>&since=<seq>` emits `{type:"ball", seq:<int>, ...}` | M07 | `backend/app/api/ws.py`, `realtime/hub.py`, `realtime/outbox_dispatcher.py` | `backend/tests/test_websocket_hub.py` | `PASS` (validation, Origin 1008, canonical payload) | — | `PASS` (local) |
| `REQ-WS-RECOVERY` | HWM chunked replay + live buffer + outbox ascending retry + client dedup/gap fill | M07 | `backend/app/realtime/hub.py`, `outbox_dispatcher.py` | `test_websocket_hub.py` | `PASS` (>256 replay, race handoff, restart `[533,534,535]`) | — | `PASS` (local) |
| `REQ-WS-SCALE` | >=50 simultaneous clients, **every** ball <1s max latency, 0 missing, 0 dupes, slow-client isolation | M07, M21 | `backend/app/realtime/hub.py` | `tests/load_test_ws.py`, `test_websocket_hub.py` | `PASS` (50 clients, 200/200, max **97.9 ms**, 0 miss/dup) | — | `PASS` (local) |
| `REQ-PRED-SUBMIT` | `POST /api/matches/:id/predictions` (`0-5`/`6-10`/`11+`, optional `cycle`), lock on 1st ball incl. illegal, unique | M08 | `backend/app/api/predictions.py`, `services/predictions.py`, `schemas/predictions.py` | `backend/tests/test_predictions.py` | `PASS` (401/404/409/422, wide/no-ball lock, races) | — | `PASS` (local) |
| `REQ-PRED-SETTLE` | Idempotent settlement (10/3/0), incomplete over voided, real-time `GET /api/matches/:id/leaderboard` | M08 | `backend/app/services/predictions.py`, `match_service.py`, `outbox_dispatcher.py` | `backend/tests/test_predictions.py` | `PASS` (10/3/0, void, rollback, causal WS order) | — | `PASS` (local) |
| `REQ-CHAT-CORE` | `POST /api/matches/:id/chat`, persistent match chat, WS broadcast, XSS-safe rendering | M09 | `backend/app/api/chat.py`, `services/chat.py`, `schemas/chat.py`, `realtime/outbox_dispatcher.py` | `backend/tests/test_chat.py` | `PASS` (401/404/422/201, plain text, mixed WS) | — | `PASS` (local) |
| `REQ-CHAT-LIMIT` | Rate limit 5 msg / 10s per fan per match (HTTP 429) | M09 | `backend/app/services/chat.py` | `backend/tests/test_chat.py` | `PASS` (429 + `Retry-After`, 10-thread barrier `5x201/5x429`, restart) | — | `PASS` (local) |
| `REQ-CHAT-MOD` | AI moderation before publish; HTTP 422 on abuse; fail-closed on outage | M10 | `backend/app/ai/provider.py`, `app/ai/moderation.py`, `app/services/chat.py`, `app/api/chat.py` | `backend/tests/test_ai_moderation.py` | `PASS` (offline adapters + live PG16 201/422/503/429; live key bench pending) | — | `PASS` (local) |
| `REQ-AI-COMM` | Grounded 1-line AI commentary for every ball (6-ball/15s batch), non-blocking, distinct `template` vs `ai` | M11 | `backend/app/ai/commentary.py`, `app/services/commentary.py`, `app/api/commentary.py`, `app/schemas/commentary.py` | `backend/tests/test_ai_commentary.py` | `PASS` (grounding, batching, retry/dead-letter, WS lane, API) | — | `PASS` (local) |
| `REQ-AI-ASK` | `POST /api/matches/:id/ask` -> `{answer}`, typed tools, evidence packet, validator, injection defense | M12 | `backend/app/ai/ask.py`, `app/schemas/ask.py`, `app/services/ask.py`, `app/api/ask.py` | `backend/tests/test_ask.py` | `PASS` (RO snapshot, grounding, 503 fail-closed, concurrency) | — | `PASS` (local) |
| `REQ-AI-SUMMARY` | 1 innings summary per innings, exactly 3 factual highlights, non-blocking | M13 | `backend/app/ai/summaries.py`, `app/schemas/summaries.py`, `app/services/summaries.py`, `app/api/summaries.py` | `backend/tests/test_summaries.py` | `PASS` (3 highlights, idempotent, concurrent 1-call, all-out/chase, fallback) | — | `PASS` (local) |
| `REQ-UI-CORE` | Original mobile-first UI: auth, scoreboard, over viz, timeline, scorecard, predictions, leaderboard, chat, AI | M14–M17 | `frontend/src/*` (M14–M17 complete) | `DesignSystem.test.tsx`, `MatchCentre.test.tsx`, `Engagement.test.tsx`, `AIFeatures.test.tsx`, `App.test.tsx` | `PASS` (35/35 Vitest, build clean, live M15–M17 API smoke; Chrome visual check pending M19) | — | `PASS` (local) |
| `REQ-UI-A11Y` | Skeletons, empty/error/reconnecting/offline states, keyboard/SR/contrast/reduced-motion | M18 | `frontend/src/components/ui/Skeleton.tsx`, `hooks/useOnlineStatus.ts`, `AuthModal.tsx`, `InningsSelector.tsx`, `ConnectionStatusBadge.tsx`, `AppShell.tsx`, `MatchesPage.tsx`, `MatchCentrePage.tsx` | `Resilience.test.tsx` + M14–M17 regression suite | `PASS` (42/42 Vitest, build clean; 6-viewport Chrome check pending M19) | — | `PASS` (local) |
| `REQ-QA-E2E` | Contract, integration & Playwright E2E tests passing | M19 | TBD | TBD | — | — | `NOT_STARTED` |
| `REQ-DEPLOY` | Always-on public HTTPS + WSS + persistent PG 16 (no ball deletion) + early M07 check | M07, M20 | TBD | TBD | — | — | `NOT_STARTED` |

## Optional Bonus Features (Strictly After Mandatory Core Passes)

| Req ID | Feature | Module | Status |
|---|---|---|---|
| `BONUS-REDIS` | Redis two-instance WebSocket scaling + single simulator leader | M22 | `DEFERRED_BONUS` |
| `BONUS-PWA` | PWA with offline scorecard clearly labeled cached/last-synced | M23 | `DEFERRED_BONUS` |
| `BONUS-PUSH` | Wicket push notifications with explicit permission | M24 | `DEFERRED_BONUS` |
| `BONUS-VOICE` | Voice Ask the Match with text fallback | M25 | `DEFERRED_BONUS` |
