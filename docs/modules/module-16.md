# Module 16 — Predictions, Leaderboard & Fan Chat UI

**Status:** `APPROVED` (commit `1064b4b`)  
**Target Date:** Dec 23, 2026  

## 1. Objective
Transform the Krikbuzz Live Match Centre (`/matches/:matchId`) and `/leaderboard` into an interactive fan experience by integrating the real M03 auth endpoints, M08 predictions & leaderboard, M09/M10 moderated fan chat, and M07 real-time WebSocket event lanes — with **zero backend modifications**, **zero new npm dependencies**, and **zero client-side business-logic duplication**.

## 2. Actual Backend Contracts Integrated
- **Auth (M03):** `POST /api/auth/signup` (`200`), `POST /api/auth/login` (`200`, generic `401`), `GET /api/auth/me` (`200`/`401`).
- **Predictions (M08):** `POST /api/matches/{matchId}/predictions` (`201`, Bearer auth, always includes `cycle`), `GET /api/matches/{matchId}/predictions/me` (`200`, statuses `pending` | `settled` | `void`, points `0` | `3` | `10`).
- **Leaderboard (M08):** `GET /api/matches/{matchId}/leaderboard` (`200`, public, `rankingMode: "sequential_tiebreak"`).
- **Chat (M09/M10):** `GET /api/matches/{matchId}/chat?limit=50` (`200`, public, ascending non-rejected), `POST /api/matches/{matchId}/chat` (`201`, Bearer auth, `{text}` `1..500`, `422` rejected/invalid, `429` + `Retry-After`, `503` fail-closed moderation outage).
- **WebSocket (M07):** Single shared `/ws?matchId={id}&since={seq}` connection delivering `ball` (strictly ball-only monotonic `seq`), `chat` (`seq=None`), `prediction_settled`, and `leaderboard` events.

## 3. Files Created & Modified
- **Created:**
  - `frontend/src/types/engagement.ts`
  - `frontend/src/lib/auth.tsx`
  - `frontend/src/components/auth/AuthModal.tsx`
  - `frontend/src/components/predictions/PredictionStatusBadge.tsx`
  - `frontend/src/components/predictions/PredictionOption.tsx`
  - `frontend/src/components/predictions/PredictionResult.tsx`
  - `frontend/src/components/predictions/PredictionCard.tsx`
  - `frontend/src/components/leaderboard/LeaderboardHeader.tsx`
  - `frontend/src/components/leaderboard/LeaderboardRow.tsx`
  - `frontend/src/components/leaderboard/LeaderboardTable.tsx`
  - `frontend/src/components/chat/ModerationFeedback.tsx`
  - `frontend/src/components/chat/ChatMessage.tsx`
  - `frontend/src/components/chat/ChatMessageList.tsx`
  - `frontend/src/components/chat/ChatComposer.tsx`
  - `frontend/src/components/chat/ChatPanel.tsx`
  - `frontend/src/components/engagement/Engagement.test.tsx`
  - `docs/modules/module-16.md`
- **Modified:**
  - `frontend/src/lib/api.ts` (added `Retry-After` parsing + auth/prediction/leaderboard/chat methods)
  - `frontend/src/hooks/useMatchSocket.ts` (added `onChatMessage`, `onPredictionSettled`, `onLeaderboardEvent` callbacks without mutating ball-only `lastSeqRef`)
  - `frontend/src/layouts/AppShell.tsx` (added `authSlot` + mobile drawer slot)
  - `frontend/src/App.tsx` (wrapped in `AuthProvider`, wired `AuthModal`, header Sign in / Sign out)
  - `frontend/src/pages/LeaderboardPage.tsx` (live match selector + real backend standings)
  - `frontend/src/pages/MatchCentrePage.tsx` (engagement section reusing single `useMatchSocket`)
  - `frontend/src/App.test.tsx`, `frontend/src/components/match/MatchCentre.test.tsx` (wrapped standalone `MatchCentrePage` renders in `AuthProvider`, kept M15 interleaved-lane WS verification test)
  - `PROGRESS.md`, `CHANGELOG.md`, `REQUIREMENTS_TRACEABILITY.md`, `docs/modules/module-15.md`
- **Backend changes:** **None** (`ZERO_BACKEND_MODIFICATIONS`).
- **New npm dependencies:** **None**.

## 4. Key Correctness & Security Decisions
1. **Explicit `cycle` on every prediction:** `PredictionCard` always sends `cycle: match.cycle` to prevent stale-cycle submissions across looping match cycles.
2. **Illegal-ball over locking:** Upcoming over calculation uses `max(ceil(legalDeliveries / 6), max(over in currentOverDeliveries for active cycle/innings)) + 1`, so a wide or no-ball on ball 0 immediately locks that over in the UI as well as on the server (`409`).
3. **Never optimistic on predictions or chat:** Predictions are shown saved only after HTTP `201`; chat messages are shown in the log only after HTTP `201` moderation approval or confirmed WS `chat` event.
4. **XSS protection:** Chat messages render exclusively via plain-text React JSX (`{message.text}`), never `dangerouslySetInnerHTML`.
5. **Fail-closed moderation honesty:** When the backend returns `422` (rejected) or `503` (provider outage/unkeyed), `ModerationFeedback` clearly tells the user their message was **not published**. `429` starts a live countdown from the `Retry-After` header.
6. **Single WebSocket connection & ball-only cursor:** `chat`, `prediction_settled`, and `leaderboard` events never modify `lastSeqRef` or trigger ball gap resyncs. `leaderboard` events trigger an authoritative `GET /api/matches/{id}/leaderboard` refresh so rankings are never computed locally.
7. **Token safety:** JWT stored in `localStorage` (`krikbuzz_auth_token`), verified on startup via `GET /api/auth/me`, cleared on `401`/logout, never logged, and never placed in URLs.

## 5. Verification Results (Honest & Reproducible)
- **Typecheck (`tsc --noEmit`):** PASS (0 errors).
- **Vitest (`npm test -- --run`):** **4/4 test files, 26/26 tests passed** (`DesignSystem.test.tsx`: 4, `App.test.tsx`: 4, `MatchCentre.test.tsx`: 9 incl. interleaved-lane WS verification, `Engagement.test.tsx`: 9).
- **Production build (`tsc -b && vite build`):** PASS (`dist/index.html` 0.92 kB, CSS 29.10 kB, JS 314.42 kB, built in 875 ms).
- **Bundle secret scan (`dist/`):** `DIST_SECRET_SCAN_CLEAN`.
- **Live Docker API smoke (`http://localhost:8000` on `demo` cycle 49 inn 2):**
  - `GET /api/health` → `200 {"status":"ok"}`
  - `POST /api/auth/signup` → `200`, `GET /api/auth/me` → `200 role=fan`
  - `POST /api/matches/demo/predictions` (`cycle=49, inn=2, over=2, bucket="6-10"`) → `201 status=pending`
  - Duplicate `POST /api/matches/demo/predictions` → `409`
  - `GET /api/matches/demo/predictions/me` → `200 count=1`
  - `GET /api/matches/demo/leaderboard` → `200 mode=sequential_tiebreak entries=0`
  - `GET /api/matches/demo/chat?limit=50` → `200 count=0`
  - `POST /api/matches/demo/chat` → `503` (honest fail-closed moderation while no `GROQ_API_KEY` / `GEMINI_API_KEY` is configured locally)
  - Temp smoke user and prediction deleted cleanly after test; `demo` deliveries/outbox untouched.
- **Live browser 6-viewport visual verification:** `PENDING / NOT EXECUTED` (Chrome remote debugging / `DevToolsActivePort` unavailable on this machine; planned for Playwright in M19).
- **Live LLM moderation benchmark (approved/rejected via real Groq/Gemini):** `PENDING / NOT EXECUTED` (no local LLM API keys configured).

## 6. Out of Scope (Deferred)
- M17 AI UI (live commentary panel, Ask the Match UI, innings summary UI).
- M18 accessibility audit & skeleton/offline polish.
- M19 Playwright E2E suite.
