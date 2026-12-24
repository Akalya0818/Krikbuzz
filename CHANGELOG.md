# Changelog

All notable changes to Krikbuzz Live are documented here.

## [0.27.0] — 2026-12-24 (Module 27)
### Added
- Final walkthrough & demonstration guide (`WALKTHROUGH.md`) covering the 3-minute live demo sequence, 10-minute technical deep dive, 12 interviewer Q&A pairs, startup & honest fallback plans, and evidence checklist.
- Created `docs/modules/module-27.md` and linked `WALKTHROUGH.md` from `README.md`.

## [0.26.0] — 2026-12-24 (Module 26)
### Added
- Competition submission dossier (`SUBMISSION.md`) and comprehensive security audit report (`docs/modules/module-26.md`).
### Updated
- Refreshed `README.md`, `ARCHITECTURE.md` (with full M00–M26 Mermaid overview), `SECURITY.md` (M14–M26 controls & limitations), `PROGRESS.md`, and `docs/modules/module-25.md`.
- Verified static XSS/SQLi scans clean, zero tracked `.env` files, `0` frontend production dependency vulnerabilities (`5` dev-only advisories documented without blind force-upgrades), `ruff check app tests` clean, `58` non-PG pytest passing, and `58/58` Vitest passing.

## [0.25.0] — 2026-12-24 (Module 25)
### Added
- Browser-native speech recognition hook (`frontend/src/hooks/useSpeechRecognition.ts`) supporting explicit user-triggered capture (`idle`/`listening`/`transcript_ready`/`unsupported`/`permission_denied`/`error`), interim vs final transcript separation, 300-char safety trim, discard/edit flow, and automatic abort on match switch/unmount.
- Browser-native speech synthesis hook (`frontend/src/hooks/useSpeechSynthesis.ts`) with explicit `Read Answer Aloud` / `Stop Speech` controls, cancelling previous speech before new playback and on unmount/match switch.
- Integrated optional voice controls into `AskQuestionForm.tsx`, `AskAnswer.tsx`, and `AskTheMatchPanel.tsx` preserving the exact M12 `POST /api/matches/{matchId}/ask` contract, never auto-submitting interim transcripts, never auto-speaking answers, speaking **only** verified+supported backend `answer` text, and disclosing honest browser speech privacy limitations.
- Comprehensive mocked speech API test suite (`frontend/src/components/ai/VoiceAsk.test.tsx`); **9/9 files, 58/58 Vitest passing**, clean `tsc -b && vite build`.

## [0.24.0] — 2026-12-24 (Module 24)
### Added
- Normalized Web Push persistence models (`PushSubscription`, `NotificationPreference`, `NotificationJob`) in `backend/app/db/models.py` and reversible Alembic migration `m24_push_notifications.py`.
- Opt-in Web Push API (`backend/app/api/push.py`, `backend/app/schemas/push.py`, `backend/app/services/push.py`): `GET /api/push/config` (public VAPID key only), authenticated `GET`/`POST`/`DELETE /api/push/subscriptions` (strict ownership + masked hosts), and `GET`/`PUT /api/push/preferences` (global, category, and per-match mute enforcement).
- Idempotent `enqueue_match_alert_jobs()` + bounded exponential backoff / `dead_letter` / expired (`404`/`410`) subscription cleanup in `process_pending_notification_jobs()`.
- Extended `backend/app/core/config.py`, `.env.example`, and `/api/metrics` (`push` summary — zero secrets/endpoints exposed).
- Service worker `push` and `notificationclick` listeners in `frontend/public/sw.js` with strict same-origin `SAFE_MATCH_ID_RE` validation (preserving M23 offline allowlist intact).
- Accessible opt-in `NotificationSettingsCard.tsx` (never auto-requests permission on load; handles `default`/`granted`/`denied`/unsupported).
- M24 tests (`backend/tests/test_push.py` + `frontend/src/components/notifications/Notifications.test.tsx`).

## [0.23.0] — 2026-12-24 (Module 23)
### Added
- Installable PWA manifest (`frontend/public/manifest.webmanifest`) and original Night Stadium PNG icons (`icon-192.png`, `icon-512.png`, `icon-maskable-512.png`), linked in `frontend/index.html`.
- Zero-dependency service worker (`frontend/public/sw.js`) with strict allowlist caching (versioned app shell + immutable `/assets/*` only; NEVER caches non-GET, `Authorization`, `/api/*`, `/ws`, or cross-origin; removes only `krikbuzz-*` obsolete caches; waits for explicit `SKIP_WAITING`).
- Bounded offline public match scorecard cache (`frontend/src/lib/offlineCache.ts`, max 5 matches, refuses stale `lastSeq` downgrade, handles `QuotaExceededError`/unavailable storage safely, zero tokens or private data stored).
- `usePwa` hook (`frontend/src/hooks/usePwa.ts`) for safe SW registration, update-available banner (`Refresh` / `Later` in `AppShell.tsx`), and optional `beforeinstallprompt` install button.
- Honest offline scorecard fallback in `MatchCentrePage.tsx` (explicit `Offline snapshot (stale — not live)` banner + last synced time, `Disconnected` badge, offline empty state when uncached, auto-revalidate on `online`).
- Updated `frontend/nginx.conf` with `no-cache` rules for `/sw.js` and `/manifest.webmanifest`.
- M23 test suite (`frontend/src/lib/pwa.test.tsx`); **7/7 files, 48/48 Vitest passing**, clean `vite build`, `DIST_SECRET_SCAN_CLEAN`.

## [0.22.0] — 2026-12-24 (Module 22)
### Added
- Optional Redis Pub/Sub cross-instance WebSocket bridge (`backend/app/realtime/redis_bridge.py`) with lazy-imported `redis.asyncio` transport, `origin == instance_id` self-echo suppression, bounded exponential reconnect, degraded-state reporting, and zero secret exposure in metrics.
- Extended `MatchWebSocketHub` with `broadcast_local()` / `broadcast()` / `set_event_bridge()`, leaving single-instance mode default and preserving all PostgreSQL advisory locks, chat rate limiting, and outbox durability unchanged.
- Added `REDIS_ENABLED`, `REDIS_URL`, `REDIS_CHANNEL_PREFIX`, `REDIS_CONNECT_TIMEOUT_SECONDS`, and `INSTANCE_ID` config validation (fails fast when `REDIS_ENABLED=true` without `REDIS_URL`), extended `/api/health/ready` (`redis: disabled|ok|degraded`) and `/api/metrics` (`redis` object), and updated `.env.example`.
- Added local two-instance Compose stack (`docker-compose.multi.yml`: internal-only PG 16 + Redis 7, `backend-a` on `127.0.0.1:8001`, `backend-b` on `127.0.0.1:8002`); existing `docker-compose.yml` and `docker-compose.prod.yml` untouched.
- Deterministic two-instance integration tests & 50-client comparative benchmark (`backend/tests/test_redis_bridge.py`) verifying Scenarios A–F (`1,000/1,000` ok, P50 `1.34 ms`, P95 `3.35 ms`, P99 `6.46 ms`, MAX `6.80 ms` in-process).

## [0.21.0] — 2026-12-24 (Module 21)
### Added
- Repeatable 50-client WebSocket & HTTP load/reconnect validation harness (`backend/tests/load_test_m21.py`) supporting `--mode inprocess` (real `MatchWebSocketHub` & FastAPI ASGI app, zero Docker needed) and `--mode live` (live Docker Compose backend).
- Executed real measured in-process 50-client benchmarks across Scenarios A–E: normal fan-out (`1,000/1,000` delivered, `0` missing/dupes/OOO, P50 `8.07 ms`, P95 `13.67 ms`, P99 `14.62 ms`, MAX `15.59 ms`), partial disconnect & cursor recovery (`0` missing/dupes), staggered mass reconnect (`50/50` in `148.69 ms`), slow-client backpressure (`5/5` slow closed, `45/45` healthy complete), interleaved non-ball cursor isolation (`PASS`), and 50-client HTTP load (`1,284.5 RPS`, `0` errors, P99 `39.75 ms`).
- Live Docker PG16/outbox/simulator/Playwright-live checks remain honestly marked `BLOCKED` while Docker Desktop daemon is stopped.

## [0.20.0] — 2026-12-24 (Module 20)
### Added
- Multi-stage non-root production `backend/Dockerfile` (`python:3.13-slim`, wheels stage, `appuser`, `HEALTHCHECK`, `--workers 1` documented, `--proxy-headers`, `--timeout-graceful-shutdown 15`) and `backend/.dockerignore`.
- Multi-stage non-root `frontend/Dockerfile` (`node:22-alpine` → `nginxinc/nginx-unprivileged:1.27-alpine` on port `8080`), `frontend/nginx.conf` (SPA fallback, gzip, immutable `/assets/`, `no-cache` `index.html`, security headers, `/healthz`), and `frontend/.dockerignore`.
- Separated `docker-compose.prod.yml` (internal-only Postgres network, zero hardcoded secrets, `${VAR:?...}` required vars, healthchecks, `stop_grace_period: 20s`, persistent `krikbuzz_pgdata_prod` volume); local `docker-compose.yml` untouched.
- Backend readiness probe `GET /api/health/ready` (DB `SELECT 1` only — LLM outages never fail core readiness), lightweight `GET /api/metrics` (HTTP counts, 4xx/5xx, avg latency, uptime, WS/leader flags, toggleable via `METRICS_ENABLED`), HTTP security headers middleware (`SECURITY_HEADERS_ENABLED`), production OpenAPI docs disabled (`/docs`, `/redoc`, `/openapi.json` → `404`), structured HTTP access logs, and secret redaction in `JsonFormatter` (`Bearer`, `sk-*`, `gsk_*`, `AIza*`).
- Full 13-section operational runbook in `DEPLOYMENT.md` and updated `.env.example`.
- Observability & security-hardening test suite (`backend/tests/test_observability.py`).

## [0.19.0] — 2026-12-24 (Module 19)
### Added
- Backend API contract test suite (`backend/tests/test_api_contracts.py`) verifying OpenAPI routes for all mandatory endpoints, `/api/health` + `X-Request-ID`, Bearer `401` + `WWW-Authenticate` enforcement, strict Pydantic `extra="forbid"` `422` validation, and query/path bounds.
- Playwright E2E infrastructure (`frontend/playwright.config.ts`, `frontend/e2e/krikbuzz.spec.ts`, `@playwright/test` devDependency using installed Google Chrome `channel: "chrome"`, `test:e2e` npm script) covering Journeys A–F and all 6 mandatory viewports (`360px`, `390px`, `768px`, `1024px`, `1440px`, `1920px`) with PNG screenshot artifacts.
- Excluded `e2e/**` from Vitest in `frontend/vite.config.ts` and ignored `frontend/test-results/` and `frontend/playwright-report/` in `.gitignore`.
### Fixed
- Visual polish discovered by real Chrome screenshots: `flex-wrap` on `ChatPanel` header so `"Fan Chat"` never truncates at `360px`, and `whitespace-nowrap shrink-0` on `Sign in to predict` / `Sign in to chat` CTA buttons so they stay single-line on desktop.
- Added deterministic `waitFor` before accessing `MockWebSocket.instances[0]` in `MatchCentre.test.tsx`.

## [0.18.0] — 2026-12-24 (Module 18)
### Added
- `Skeleton` primitive (`frontend/src/components/ui/Skeleton.tsx`) respecting `prefers-reduced-motion`, used for initial loading layouts on `MatchesPage` and `MatchCentrePage`.
- `useOnlineStatus` hook (`frontend/src/hooks/useOnlineStatus.ts`) and accessible offline status banner in `AppShell.tsx` (`role="status"`, `aria-live="polite"`).
- `formatUserFacingError` helper (`frontend/src/lib/api.ts`) sanitizing raw network errors (`TypeError: Failed to fetch`) and HTTP status messages (`401`/`403`/`500`/`503`) without leaking internal traces.
- Focus-trapping, `aria-invalid`, and trigger focus restoration on close inside `AuthModal.tsx` (`max-h-[90vh] overflow-y-auto` for short mobile viewports).
- WAI-ARIA `ArrowLeft`/`ArrowRight`/`Home`/`End` keyboard navigation and roving `tabIndex` inside `InningsSelector.tsx`.
- Polite `aria-live="polite"` status region wrapping `ConnectionStatusBadge.tsx`.
- Non-destructive refresh behavior on `MatchesPage.tsx` (keeps valid cards visible during manual refresh and preserves them with an inline alert if refresh fails).
- Explicit state reset (`incomingChat`, `incomingCommentary`, `recentBalls`) on `matchId` change in `MatchCentrePage.tsx`.
- M18 accessibility & resilience test suite (`frontend/src/components/Resilience.test.tsx`); **6/6 files, 42/42 Vitest passing**, clean `tsc -b && vite build`.

## [0.17.0] — 2026-12-24 (Module 17)
### Added
- Typed AI API and WebSocket contracts (`frontend/src/types/ai.ts`) and client helpers in `frontend/src/lib/api.ts` for M11 (`GET /api/matches/:id/commentary?limit=50`), M12 (`POST /api/matches/:id/ask`), and M13 (`GET /api/matches/:id/summaries`, `POST /api/matches/:id/innings/:inningsNo/summary`).
- Extended single shared `useMatchSocket` hook with `onCommentaryEvent` callback without mutating the ball-only `lastSeqRef` cursor.
- AI Live Commentary UI (`AICommentaryPanel`, `CommentaryTimeline`, `CommentaryItem`) with chronological `seq` ordering, `AI` vs `Template` source badges, idempotent merging (never downgrades `ai` back to `template`), template-only honest notice, and empty/error states.
- Ask the Match UI (`AskTheMatchPanel`, `AskQuestionForm`, `AskAnswer`) with empty/max-300 validation, duplicate-submit prevention, plain-text safe rendering, `Verified`/`Unverified`/`Unavailable` badges, compact backend-supplied evidence chips, and honest `503`/`422`/`404` handling.
- AI Innings Summary UI (`InningsSummaryPanel`, `InningsSummaryCard`, `SummaryHighlight`) displaying backend-persisted summaries (zero auto LLM calls on load), innings tabs, exact 3 highlights, `AI Summary` vs `Template Fallback` labeling, and explicit `Generate Inn N Summary` button for completed innings.
- Integrated into `MatchCentrePage` alongside existing scorecards and engagement panels; updated footer in `AppShell.tsx`.
- Comprehensive M17 tests (`frontend/src/components/ai/AIFeatures.test.tsx`); **5/5 files, 35/35 Vitest passing**, clean `tsc -b && vite build`, `DIST_SECRET_SCAN_CLEAN`, and live Docker API smoke tests passed.

## [0.16.0] — 2026-12-24 (Module 16)
### Added
- Frontend authentication context & accessible dialog (`frontend/src/lib/auth.tsx`, `frontend/src/components/auth/AuthModal.tsx`) wired to `POST /api/auth/signup`, `POST /api/auth/login`, and `GET /api/auth/me` with `localStorage` session verification and safe header `authSlot` in `AppShell`.
- Typed engagement API & WS contracts (`frontend/src/types/engagement.ts`, `frontend/src/lib/api.ts`) including `Retry-After` parsing on `ApiError`.
- Predictions UI (`PredictionCard`, `PredictionOption`, `PredictionResult`, `PredictionStatusBadge`) always sending explicit `cycle`, locking overs on any committed delivery (including illegal wides/no-balls), handling `201`/`401`/`409`/`422`, and refreshing on WS `prediction_settled`.
- Leaderboard UI (`LeaderboardTable`, `LeaderboardHeader`, `LeaderboardRow`) and real `LeaderboardPage` (`/leaderboard`) preserving exact backend `sequential_tiebreak` ranking, highlighting only the authenticated user, and refreshing authoritatively on WS `leaderboard`.
- Fan Chat UI (`ChatPanel`, `ChatComposer`, `ChatMessageList`, `ChatMessage`, `ModerationFeedback`) with XSS-safe plain-text JSX rendering, `500`-char composer, chronological ID deduplication, `422` non-published rejection feedback, `429` live `Retry-After` cooldown, and `503` fail-closed moderation outage state.
- Extended single shared `useMatchSocket` hook with `onChatMessage`, `onPredictionSettled`, and `onLeaderboardEvent` callbacks without ever mutating the ball-only `lastSeqRef` cursor.
- Comprehensive M16 + interleaved-lane WS tests (`26/26` Vitest passing, clean `tsc -b && vite build`, `DIST_SECRET_SCAN_CLEAN`) and live Docker API smoke verification (`201` prediction, `409` dup, `200` leaderboard, `503` unkeyed fail-closed chat).

## [0.15.0] — 2026-12-24 (Module 15)
### Added
- Strongly typed match API client (`frontend/src/types/match.ts`, `frontend/src/lib/api.ts`) integrating `GET /api/matches`, `GET /api/matches/:id`, and `GET /api/matches/:id/balls?since=<seq>` with `AbortSignal`, typed `ApiError`, and runtime shape checks.
- Race-safe WebSocket hook (`frontend/src/hooks/useMatchSocket.ts`) connecting to `/ws?matchId=<id>&since=<seq>` with deduplication, sequence-gap detection & REST snapshot resync, honest connection states (`connecting`/`connected`/`reconnecting`/`resynchronizing`/`disconnected`), exponential backoff, and clean unmount teardown.
- Live Match Centre components (`MatchHeader`, `ConnectionStatusBadge`, `LiveScoreboard`, `CurrentCreaseCard`, `RecentBallTimeline`, `BattingScorecardTable`, `BowlingScorecardTable`, `InningsSelector`) and `MatchCentrePage` (`/matches/:matchId`) + real `MatchesPage` (`/matches`).
- Comprehensive unit/API/WS/component test suite (`16/16` Vitest passing, zero warnings), clean `tsc -b && vite build`, and live backend CORS/REST/WS contract smoke test.

## [0.14.0] — 2026-12-24 (Module 14)
### Added
- Original dark-first Krikbuzz Live design token system (`frontend/src/styles/tokens.css`, mapped into Tailwind v4 `@theme` in `frontend/src/index.css`) covering midnight navy surfaces, vivid cricket emerald primary accent, restrained electric blue secondary accent, semantic status tokens, `Space Grotesk` / `Inter` / `JetBrains Mono` typography with fallbacks, spacing, radius, elevation, motion, focus-visible ring, and `prefers-reduced-motion` support.
- Zero-dependency reusable UI library (`Button`, `IconButton`, `Card`, `Badge`, `LoadingIndicator`, `EmptyState`, `ErrorState`, inline SVG `Icons`), layout primitives (`PageContainer`, `SectionHeading`), navigation (`BrandMark`, `NavItem`), and cricket visual primitives (`TeamAvatar`, `ScoreTypography`, `LiveStatusIndicator`, `MatchStatusBadge`, `OversDisplay`, `StatPill`).
- Responsive `AppShell` with skip link, sticky desktop top navigation, compact mobile header with accessible `aria-expanded` slide-down menu (Escape-to-close), footer, and zero-dependency typed History API router (`/`, `/matches`, `/leaderboard`).
- Pages: `HomePage` (editorial hero, real live `/api/health` probe with retry, honest placeholder-dash primitive preview), `MatchesPage` (M15 placeholder), `LeaderboardPage` (M16 placeholder).
- Vitest + React Testing Library suite (`8/8` tests passing, zero warnings) and clean `tsc -b && vite build`. Live browser 6-viewport screenshot/overflow verification marked **pending** (Chrome remote debugging unavailable).

## [0.13.0] — 2026-12-24 (Module 13)
### Added
- Grounded AI innings summary system (`app/ai/summaries.py`, `app/schemas/summaries.py`, `app/services/summaries.py`, `app/api/summaries.py`) reusing existing M02 `innings_summaries` (`UNIQUE(innings_id)`, `CHECK` enforcing **exactly 3** highlights), M04 deterministic engine stats, and M10's `LLMProvider`.
- Endpoints: `GET /api/matches/{match_id}/summaries`, `GET /api/matches/{match_id}/innings/{innings_no}/summary?cycle=<n>`, and idempotent `POST /api/matches/{match_id}/innings/{innings_no}/summary` (in-process per-`innings_id` lock + DB `UNIQUE(innings_id)` prevents duplicate LLM calls under concurrency).
- Deterministic analytics & evidence: overview, top/lower-order batting, bowling with maidens & economy, partnerships, fall of wickets, scaled powerplay/middle/death phases, over-by-over progression, and data-backed turning points.
- Strict grounding validator rejecting wrong scores, targets, overs, unsupported stats, invented players, or prompt/secret leaks — falling back cleanly to verified deterministic `source='template'` (`model=NULL`) on hallucination or provider outage.
- Unit & live PostgreSQL 16 test suite (`tests/test_summaries.py`).

## [0.12.0] — 2026-12-24 (Module 12)
### Added
- Grounded Ask the Match endpoint `POST /api/matches/{match_id}/ask` (`app/api/ask.py`, `app/schemas/ask.py`, `app/services/ask.py`, `app/ai/ask.py`), reusing M04 deterministic engine calculations (`_reconstruct_active_innings`, `format_overs`, `calculate_run_rate`) and M10's `LLMProvider`.
- Read-only `REPEATABLE READ` snapshot builder constructing a compact, verified `evidence` packet (current score, target, runs/balls remaining, required run rate, active partnership, fall of wickets, batting/bowling scorecards, top batter/bowler, recent overs/deliveries, latest completed cycle result) committed **before** invoking the LLM.
- Deterministic post-generation validator rejecting invalid scores, targets, overs (with rate-context allowance for verified decimal run rates), unsupported statistics, invented player names, and prompt/secret leaks (`verified: false` safe fallback; unavailable facts return `supported: false`).
- Full unit & live PostgreSQL 16 test suite (`tests/test_ask.py`).

## [0.11.0] — 2026-12-24 (Module 11)
### Added
- Grounded AI commentary generator & validator (`app/ai/commentary.py`) with bounded `BallContextPacket`, strict Pydantic `CommentaryBatchOutput`, factual deterministic fallback for every delivery type, and validator rejecting hallucinated sixes, boundaries, wickets, wrong dismissal types, extras, scores, overs, run counts, uninvolved squad players, and invented proper nouns.
- Non-blocking micro-batched commentary worker (`app/services/commentary.py`) using existing M02 `ai_jobs` (`kind='commentary_batch'`, unique `idempotency_key`, `SKIP LOCKED`, `max_attempts=3` → `dead_letter`) and updating `ai_commentary` in place (`source='template'` → `'ai'`, `model=<model>`) with zero DB locks held during LLM HTTP calls. Single-leader PostgreSQL advisory lock `202612210011` (`COMMENTARY_WORKER_ENABLED=false` by default until real API key configured).
- Dedicated Phase 4 `commentary` lane in `BallOutboxDispatcher` (independent of ball/settlement/chat lanes; never mutates `last_sent_seq`).
- Public `GET /api/matches/{match_id}/commentary?limit=50` endpoint (`1..200`, ascending `seq`, `Cache-Control: no-store`, honest `template` vs `ai` labeling).
- Full unit & live PostgreSQL 16 test suite (`tests/test_ai_commentary.py`).

## [0.10.0] — 2026-12-24 (Module 10)
### Added
- Provider-agnostic LLM abstraction (`app/ai/provider.py`) with Python 3.13 generic `LLMProvider` protocol, strict JSON + Pydantic validation, timeouts, bounded transient retries, token/latency metrics, `GroqProvider`, `GeminiProvider` (key sent in `x-goog-api-key` header, never URL), and test-only `FakeLLMProvider` (forbidden in `production`). Reuses pinned `httpx==0.28.1` with zero new dependencies.
- Fail-closed AI chat moderation (`app/ai/moderation.py`) with strict `ModerationOutput` decision/category consistency validation, prompt-injection JSON delimiting, and structured metric logs.
- Two-short-transaction boundary in `services/chat.py`: Tx 1 verifies match & advisory-locked 5/10s rate limit before releasing locks and calling the LLM (zero DB connections held over HTTP; 6th send returns `429` with `0` LLM calls); Tx 2 re-verifies rate limit, persists `rejected` with zero outbox row (`422`), or atomically persists `approved` + `ws_outbox` (`201`). Missing keys, timeouts, outages, malformed JSON, and invalid schemas fail closed (`503`, zero DB rows).
- Live provider benchmark CLI (`tests/benchmark_llm_moderation.py`, live run **pending** local API keys) and full test suite (`tests/test_ai_moderation.py`).

## [0.9.0] — 2026-12-24 (Module 09)
### Added
- `POST /api/matches/{match_id}/chat` (Bearer auth, strict `extra="forbid"`, trim `1..500`, rejects null bytes / invalid control chars, plain-text storage, `ModerationHook` deferral seam marking `moderation_status='pending'` / `moderation_reason='m09_unmoderated_deferred_to_m10'`) and public `GET /api/matches/{match_id}/chat?limit=50` (`1..200`, ascending chronological order, `Cache-Control: no-store`, zero private fields).
- PostgreSQL-backed sliding-window rate limiter (`5` messages / `10s` per `(match_id, user_id)`) serialized via transaction-scoped `pg_advisory_xact_lock` (BLAKE2b 64-bit key) using PostgreSQL `func.now()`, returning HTTP `429` with `Retry-After`.
- Dedicated Phase 3 `chat` lane in `BallOutboxDispatcher` (`seq=NULL`, `idempotency_key="chat:{msg_id}"`, strict insertion `id ASC` order, independent of ball head-of-line and causal settlement lanes; never mutates `ClientSession.last_sent_seq`).
- Live PostgreSQL 16 test suite (`tests/test_chat.py`) covering validation, XSS plain text, N+1 check, 10-thread concurrency barrier (`5x201, 5x429`), restart persistence, rollback, poison-chat isolation, and mixed `ball → chat → ball → prediction_settled → leaderboard` WebSocket order.

## [0.8.0] — 2026-12-21 (Module 08)
### Added
- `POST /api/matches/{match_id}/predictions` (strict `extra="forbid"`, optional `cycle` stale guard, global `match → cycle → innings` lock order, locks on illegal first deliveries), public `GET /api/matches/{match_id}/leaderboard` (sequential deterministic 4-level tie-break), and `GET /api/matches/{match_id}/predictions/me`.
- Transactional idempotent settlement (`10`/`3`/`0` points via `ON CONFLICT DO NOTHING`) and voiding of partial/future overs on innings completion inside `advance_match_delivery`.
- Two-phase causal outbox dispatcher lane publishing `prediction_settled` and `leaderboard` snapshots strictly after their causing `ball` event (`seq <= row.seq`).
- `DEPLOYMENT.md` documenting Fly.io Managed Postgres Developer 20-connection budget (no provisioning performed yet).
- `tests/test_predictions.py` covering scoring matrix, API/auth/validation, wide/no-ball locking, voiding, rollback, concurrent races, and causal WS ordering.

## [0.7.0] — 2026-12-21 (Module 07)
### Added
- Public match-scoped WebSocket `/ws?matchId=<id>&since=<seq>` (`app/api/ws.py`) with strict `matchId`/`since` validation, browser `Origin` enforcement (`1008`), non-browser client support, and clean disconnect teardown.
- `MatchWebSocketHub` (`app/realtime/hub.py`) with explicit `asyncio.Lock` `REPLAYING` → `DRAINING` → `LIVE` state machine, subscribe-before-replay, bounded replay concurrency semaphore (`4`), chunked direct backpressure (>256 balls supported), single writer per client, idle `ping` heartbeats, and slow-client isolation (`1013`).
- `BallOutboxDispatcher` (`app/realtime/outbox_dispatcher.py`) publishing `event_type="ball"` strictly head-of-line per match in ascending `seq` order under fixed 64-bit PostgreSQL advisory lock `202612210007`, with post-commit wake and `0.25s` fallback poll.
- Realtime observability endpoint `GET /api/health/realtime`.
- Comprehensive WS/outbox tests (`test_websocket_hub.py`) and real 50-client async network load test (`tests/load_test_ws.py`).

## [0.6.0] — 2026-12-21 (Module 06)
### Added
- Canonical shared ball-event projector (`app/services/events.py`) reused across M05 `ws_outbox`, M06 REST replay, and M07 WebSockets.
- Public read-only `REPEATABLE READ` snapshot APIs: `GET /api/matches`, `GET /api/matches/{match_id}` (deterministic M04 scorecards & current over incl. extras), and HWM chunked streaming `GET /api/matches/{match_id}/balls?since=<seq>`.
- Explicit Pydantic match/replay response schemas (`app/schemas/matches.py`).
- Live PostgreSQL 16 test suite (`test_match_apis.py`) covering HWM isolation, outbox parity, N+1 check, missing commentary, scorecard reconciliation, and `uq_deliveries_match_seq` index plan.

## [0.5.0] — 2026-12-21 (Module 05)
### Added
- Concurrency-safe idempotent seeding (`match_seed.py`) with original fictional teams (`Deccan Strikers` vs `Coastal Falcons`, 11 players each), 6-over default `"demo"` match, and `next_seq=1` ("next sequence to allocate").
- Single authoritative transactional delivery service (`match_service.py`) sharing `SELECT ... FOR UPDATE` row locks, bounded active-innings reconstruction (`O(balls in active innings)`), rollback-safe RNG state, over summaries, factual `template` commentary placeholder, innings/cycle transitions (win/loss/tie), and atomic `ws_outbox` writes.
- Single-leader background simulator (`simulator.py`) holding fixed 64-bit PostgreSQL session advisory lock (`202612210005`) on a dedicated connection with monotonic 2.5s scheduling and bounded retry backoff.
- Admin-only `POST /api/matches/{id}/simulate` endpoint (`401`/`403`/`404`/`200`).
- Live PostgreSQL 16 simulator test suite (`test_simulator.py`).

## [0.4.0] — 2026-12-21 (Module 04)
### Added
- Pure, deeply immutable cricket scoring engine (`app/cricket/rules.py`) covering the documented rules subset (zero FastAPI/SQLAlchemy/LLM imports).
- Explicit `DeliveryEvent` components (`runs_batter`, `wides`, `no_balls`, `byes`, `leg_byes`, `completed_running_runs`, `is_boundary`, dismissal fields) preventing `total_runs % 2` strike bugs.
- Isolated seeded `DeliveryGenerator` with JSON-safe `random.Random` state serialization/restoration.
- 10 dedicated unit/invariant tests including 600-delivery multi-innings validation (`test_cricket_engine.py`).

## [0.3.0] — 2026-12-21 (Module 03)
### Added
- `POST /api/auth/signup`, `POST /api/auth/login`, and helper `GET /api/auth/me` with strict `extra="forbid"` Pydantic schemas and explicit `UserPublic` response serialization.
- Argon2id (`argon2-cffi`) password hashing with unique per-user salts, rehashing hook, and dummy verification against user enumeration.
- PyJWT HS256 access tokens (`sub`, `iat`, `exp`, `iss`, `aud`), strict claim validation, 60m default lifetime, and PostgreSQL-backed RBAC (`get_current_user`, `require_admin`).
- Idempotent environment-based administrator bootstrap refusing silent promotion and password overwrite.
- `SECURITY.md` and live PostgreSQL 16 auth test suite (`test_auth.py`).

## [0.2.0] — 2026-12-21 (Module 02)
### Added
- SQLAlchemy 2.0 typed declarative schema with 15 PostgreSQL 16 tables, UTC `TIMESTAMPTZ` defaults, explicit `ON DELETE RESTRICT` foreign keys, named `CHECK` constraints, and partial/functional unique indexes.
- Deterministic Alembic initial migration (`3c4b262ba623`) verified via `upgrade head` → `check` → `downgrade base` → `upgrade head`.
- Live PostgreSQL 16 schema constraint & two-connection concurrency test suite (`test_schema_constraints.py`).
- Full schema reference in `DATABASE_DESIGN.md`.

## [0.1.0] — 2026-12-21 (Module 01)
### Added
- Monorepo layout (`backend/`, `frontend/`, `.github/workflows/ci.yml`).
- Isolated Python 3.13 backend foundation with pinned `requirements.txt`, `pydantic-settings` validation, structured JSON logging, request-ID middleware, explicit CORS origins, and `GET /api/health` returning `{"status":"ok"}`.
- Docker Compose configuration for persistent PostgreSQL 16 (`krikbuzz_pgdata`), DB healthcheck, and backend startup dependency check (`service_healthy`).
- Minimal React 19 + TypeScript + Vite + Tailwind CSS v4 frontend reading `VITE_API_URL` / `VITE_WS_URL` and checking live `/api/health`.
- GitHub Actions CI running backend `ruff` + `pytest`, frontend `npm ci` + typecheck + Vitest + production build, and `docker compose config --quiet`.
- Configurable ports and `.env.example` / `.gitignore` secret protection.

## [0.0.1] — 2026-12-21 (Module 00)
### Added
- Fresh Git repository initialization and architecture/feasibility documentation baseline (`PROGRESS.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `REQUIREMENTS_TRACEABILITY.md`, `API_CONTRACT.md`, `AI_USAGE.md`, `docs/modules/module-00.md`).
