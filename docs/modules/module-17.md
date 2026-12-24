# Module 17 — AI Commentary, Ask the Match & Innings Summary UI

**Status:** `APPROVED` (commit `a0ebfb0`)  
**Target Date:** Dec 23, 2026  

## 1. Objective
Build the frontend user experience for Krikbuzz Live's three grounded AI backend capabilities — **AI Live Commentary (M11)**, **Ask the Match (M12)**, and **AI Innings Summary (M13)** — reusing the existing Night Stadium design system, Match Centre layout, API client, and single shared WebSocket connection, with **zero backend modifications**, **zero new npm dependencies**, and **zero fabricated AI responses**.

## 2. Actual Backend Contracts Integrated (Verified Directly From Source)
- **M11 AI Live Commentary:**
  - `GET /api/matches/{matchId}/commentary?limit=50` (public, `limit` `1..200`, `Cache-Control: no-store`, `404` unknown match).
  - Response: `{ matchId: string, commentary: Array<{ seq: number, text: string, source: "ai" | "template", model: string | null, createdAt: string, updatedAt: string }> }`.
  - WebSocket Phase 4 event (`type: "commentary"`): `{ type: "commentary", v: 1, matchId, seq, source, model, text, createdAt }` (never mutates ball-only `lastSeqRef`).
- **M12 Ask the Match:**
  - `POST /api/matches/{matchId}/ask` (public per mandatory contract).
  - Request: `{ question: string }` (trimmed `1..300` chars, `extra="forbid"`, no control chars/null bytes).
  - Response (`200`): `{ answer: string, verified: boolean, supported: boolean, evidence: Record<string, unknown> }`.
  - Errors: `404` unknown match, `422` invalid question, `503` provider unavailable/unkeyed.
- **M13 AI Innings Summary:**
  - `GET /api/matches/{matchId}/summaries` (public, `Cache-Control: no-store`, zero LLM calls).
  - `POST /api/matches/{matchId}/innings/{inningsNo}/summary` (public, optional `{ cycle?: number }`, idempotent, `200`, `404`, `409` still in progress).
  - Response: `{ matchId, cycle, inningsNo, inningsId, highlights: string[3], source: "ai" | "template", model, cached, fallbackReason, createdAt, overview, battingAnalysis, bowlingAnalysis, progression, turningPoints, assessment }`.

## 3. Files Created & Modified
- **Created:**
  - `frontend/src/types/ai.ts`
  - `frontend/src/components/ai/CommentaryItem.tsx`
  - `frontend/src/components/ai/CommentaryTimeline.tsx`
  - `frontend/src/components/ai/AICommentaryPanel.tsx`
  - `frontend/src/components/ai/AskQuestionForm.tsx`
  - `frontend/src/components/ai/AskAnswer.tsx`
  - `frontend/src/components/ai/AskTheMatchPanel.tsx`
  - `frontend/src/components/ai/SummaryHighlight.tsx`
  - `frontend/src/components/ai/InningsSummaryCard.tsx`
  - `frontend/src/components/ai/InningsSummaryPanel.tsx`
  - `frontend/src/components/ai/AIFeatures.test.tsx`
  - `docs/modules/module-17.md`
- **Modified:**
  - `frontend/src/lib/api.ts` (added `fetchMatchCommentary`, `askMatchQuestion`, `fetchMatchSummaries`, `generateInningsSummary`)
  - `frontend/src/hooks/useMatchSocket.ts` (added `onCommentaryEvent` callback; ball-only `lastSeqRef` untouched)
  - `frontend/src/pages/MatchCentrePage.tsx` (integrated AI section reusing the single shared `useMatchSocket`)
  - `frontend/src/layouts/AppShell.tsx` (updated footer module label)
  - `frontend/src/components/match/MatchCentre.test.tsx` (mocked `/commentary` and `/summaries` for standalone renders)
  - `PROGRESS.md`, `CHANGELOG.md`, `REQUIREMENTS_TRACEABILITY.md`, `docs/modules/module-16.md`
- **Backend changes:** **None** (`ZERO_BACKEND_MODIFICATIONS`).
- **New npm dependencies:** **None** (`ZERO_NEW_DEPS`).

## 4. Security, Honesty & Accessibility Notes
- Zero `dangerouslySetInnerHTML`: commentary lines, LLM answers, highlights, and assessments render strictly as plain-text React JSX.
- Honest source attribution everywhere:
  - Commentary distinguishes `AI` (with model name) vs `Template` and warns when only deterministic backend templates are present.
  - Merging commentary never downgrades an existing `ai` entry back to `template`.
  - Ask the Match distinguishes `Verified`, `Unverified`, and `Unavailable`, and shows honest `503` unavailable messaging without fabricating answers.
  - Innings Summary distinguishes `AI Summary` vs `Template Fallback`, preserves exact backend stats & 3 highlights, and triggers zero automatic LLM calls on page load.
- Accessibility: proper form labels, suggestion chips, `role="log"` / `role="status"` / `role="alert"` live regions, keyboard tabs, `aria-selected`, and visible focus indicators.

## 5. Verification Results (Actual Executed Runs)
- **Typecheck (`tsc --noEmit`):** PASS (0 errors).
- **Vitest (`npm test -- --run`):** **5/5 files, 35/35 tests passed** (`DesignSystem.test.tsx`: 4, `App.test.tsx`: 4, `MatchCentre.test.tsx`: 9, `Engagement.test.tsx`: 9, `AIFeatures.test.tsx`: 9).
- **Production build (`tsc -b && vite build`):** PASS (`dist/index.html` 0.92 kB, CSS 29.42 kB, JS 338.74 kB, built in 826 ms).
- **Bundle secret scan (`dist/`):** `DIST_SECRET_SCAN_CLEAN`.
- **Live Docker API smoke (`http://localhost:8000`):**
  - `GET /api/health` → `200 {'status': 'ok'}`
  - `GET /api/matches/demo/commentary?limit=5` → `200` (`count=5`, `sources={'template'}`, strictly ascending `seq`), unknown match → `404`
  - `POST /api/matches/demo/ask` → empty `422`, unkeyed fail-closed `503`, unknown match `404`
  - `GET /api/matches/demo/summaries` → `200` (`count=0`), unknown match `404`
- **Live browser visual check:** `PENDING / NOT EXECUTED` (Chrome remote debugging unavailable; scheduled for Playwright in M19).
- **Live Groq/Gemini AI outputs:** `PENDING / NOT EXECUTED` (no local API keys configured; `COMMENTARY_WORKER_ENABLED=false`).

## 6. Out of Scope (Deferred)
- M18 accessibility audit, skeleton polish, and offline/connection banner refinements.
- M19 Playwright E2E and full contract/integration suite.
