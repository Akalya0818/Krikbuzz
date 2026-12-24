# Module 18 — Accessibility, Loading, Error & Connection States

**Status:** `APPROVED` (commit `0aeef79`)  
**Target Date:** Dec 23, 2026  

## 1. Objective
Perform a focused, application-wide accessibility and resilience audit across the existing M14–M17 frontend without redesigning the Night Stadium design system, altering backend contracts, or adding npm dependencies.

## 2. Initial Audit Findings (Before Changes)
1. **Modal focus management (`AuthModal.tsx`):** Focused email on open and supported Escape, but did **not** trap `Tab`/`Shift+Tab` inside the dialog, did **not** restore focus to the trigger button on close, did **not** set `aria-invalid` on invalid fields, and lacked `max-h-[90vh] overflow-y-auto` for short mobile viewports.
2. **Offline connectivity (`AppShell.tsx`):** No browser `online`/`offline` listener or accessible offline status banner to inform users when live updates are paused.
3. **Destructive manual refresh (`MatchesPage.tsx`):** Clicking `Refresh` set `loading = true` and replaced already-visible match cards with a full-page spinner.
4. **Initial layout shift (`MatchesPage.tsx`, `MatchCentrePage.tsx`):** Initial loading rendered centered spinners rather than lightweight skeleton placeholders approximating the card/scoreboard footprint.
5. **Tab keyboard navigation (`InningsSelector.tsx`):** Exposed `role="tablist"` / `role="tab"` / `aria-selected`, but lacked roving `tabIndex` and `ArrowLeft`/`ArrowRight`/`Home`/`End` keyboard navigation.
6. **Live-region announcements (`ConnectionStatusBadge.tsx`):** Connection state badge lacked a polite `role="status"` / `aria-live="polite"` wrapper to announce reconnect/disconnect transitions without spamming rapid score ticks.
7. **Error sanitization (`lib/api.ts`):** Raw network `TypeError: Failed to fetch` and raw 5xx messages could reach user-facing error banners directly.
8. **Match switch cleanup (`MatchCentrePage.tsx`):** Needed explicit reset of `incomingChat`, `incomingCommentary`, and `recentBalls` when `matchId` changes.

## 3. Files Created & Modified
- **Created:**
  - `frontend/src/components/ui/Skeleton.tsx`
  - `frontend/src/hooks/useOnlineStatus.ts`
  - `frontend/src/components/Resilience.test.tsx`
  - `docs/modules/module-18.md`
- **Modified:**
  - `frontend/src/lib/api.ts` (added `formatUserFacingError`)
  - `frontend/src/components/auth/AuthModal.tsx` (focus trap, trigger focus restoration, `aria-invalid`, viewport scroll guard, sanitized errors)
  - `frontend/src/components/match/InningsSelector.tsx` (roving `tabIndex`, `ArrowLeft`/`ArrowRight`/`Home`/`End` keyboard navigation)
  - `frontend/src/components/match/ConnectionStatusBadge.tsx` (`role="status"` + `aria-live="polite"`)
  - `frontend/src/layouts/AppShell.tsx` (accessible offline banner via `useOnlineStatus`, footer updated to Module 18)
  - `frontend/src/pages/MatchesPage.tsx` (initial `Skeleton` cards, non-destructive `Refresh`, preserves valid data on failed refresh, sanitized error messaging)
  - `frontend/src/pages/MatchCentrePage.tsx` (initial header/scoreboard `Skeleton`, sanitized errors, explicit state reset on `matchId` change)
  - `PROGRESS.md`, `CHANGELOG.md`, `REQUIREMENTS_TRACEABILITY.md`, `docs/modules/module-17.md`
- **Backend changes:** **None** (`ZERO_BACKEND_MODIFICATIONS`).
- **New npm dependencies:** **None** (`ZERO_NEW_DEPS`).

## 4. WebSocket Resilience Verification
- Confirmed existing single shared `useMatchSocket` lifecycle preserves the **ball-only monotonic `lastSeqRef`** cursor.
- Non-ball lanes (`chat`, `commentary`, `prediction_settled`, `leaderboard`, `ping`) never mutate `lastSeqRef` or trigger gap recovery.
- Verified clean socket teardown, reconnect-timer cleanup, policy-close (`1008`) handling, and cursor reset on `matchId` change (`Resilience.test.tsx`).

## 5. Verification Results (Actual Executed Runs)
- **Typecheck (`tsc --noEmit`):** PASS (0 errors).
- **Vitest (`npm test -- --run`):** **6/6 files, 42/42 tests passed** (`DesignSystem.test.tsx`: 4, `Resilience.test.tsx`: 7, `MatchCentre.test.tsx`: 9, `Engagement.test.tsx`: 9, `AIFeatures.test.tsx`: 9, `App.test.tsx`: 4).
- **Production build (`tsc -b && vite build`):** PASS (`dist/index.html` 0.92 kB, CSS 30.15 kB, JS 343.64 kB, built in 1.48 s).
- **Bundle secret scan (`dist/`):** `DIST_SECRET_SCAN_CLEAN`.
- **6-viewport live browser verification (360 / 390 / 768 / 1024 / 1440 / 1920 px):** `PENDING / NOT EXECUTED` (Chrome remote debugging / `DevToolsActivePort` unavailable on this machine; planned for Playwright in M19).

## 6. Out of Scope (Deferred)
- M19 contract, integration & Playwright E2E tests (including automated multi-viewport checks).
- M20 public production deployment & observability.
- M21 50-client load test against production/staging.
