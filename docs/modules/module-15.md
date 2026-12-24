# Module 15 — Live Match Centre UI

**Status:** `APPROVED` (commit `c7acef3`, WS interleaved-lane verification test included in M16 commit)  
**Target Date:** Dec 23, 2026  

## 1. Objective
Connect the M14 React + TypeScript frontend to the live FastAPI and WebSocket backend, delivering a responsive, real-time Live Match Centre (`/matches` and `/matches/:matchId`) with zero duplicate cricket scoring engine and zero fabricated data.

## 2. Backend Contracts Integrated (Zero Backend Modifications!)
- `GET /api/matches` → `MatchesListResponse`
- `GET /api/matches/{matchId}` → `MatchDetailResponse`
- `GET /api/matches/{matchId}/balls?since={seq}` → `BallsReplayResponse` (typed helper ready in `src/lib/api.ts`)
- `ws://.../ws?matchId={matchId}&since={seq}` → canonical `BallEvent` (`type: "ball"`, `seq`, `scoreboard`, `commentary`, `transition`, `cycleResult`, etc.)

### Honest Contract Gaps Documented (Not Invented!)
- `GET /api/matches/{matchId}` does **not** expose per-bowler `maidens`, `wides`/`noBalls`, `fallOfWickets`, or `partnerships`. Those are **not** fabricated in M15 (only authoritative `overs`, `runsConceded`, `wickets`, plus formatted `econ = runs*6/legalBalls` are shown). FoW/partnerships are surfaced in M17 via M12/M13 AI endpoints.
- Leftover empty debug match `dbg-27b321` (`lastSeq: 0`) exists in the local DB from an earlier M08 debug run; left untouched per DB safety rules.

## 3. Files Created & Modified
- **Created:** `src/types/match.ts`, `src/lib/api.ts`, `src/hooks/useMatchSocket.ts`, `src/components/match/*` (8 components + `MatchCentre.test.tsx`), `src/pages/MatchCentrePage.tsx`, `docs/modules/module-15.md`
- **Modified:** `src/lib/router.ts`, `src/components/navigation/BrandMark.tsx`, `src/components/navigation/NavItem.tsx`, `src/layouts/AppShell.tsx`, `src/pages/HomePage.tsx`, `src/pages/MatchesPage.tsx`, `src/pages/LeaderboardPage.tsx`, `src/App.tsx`, `src/App.test.tsx`, `PROGRESS.md`, `CHANGELOG.md`, `docs/modules/module-14.md`
- **Backend changes:** **None** (`ZERO_BACKEND_MODIFICATIONS`).
- **New npm dependencies:** **None**.

## 4. WebSocket Protocol & Sequence Handling (`useMatchSocket.ts`)
- Connects using exact M07 URL: `${clientEnv.wsUrl}/ws?matchId={id}&since={lastSeq}`.
- Tracks `lastSeqRef` seeded from authoritative REST snapshot `lastSeq`.
- Ignores `ping` and non-ball lanes (`chat`, `commentary`, `prediction_settled`, `leaderboard`) without altering `lastSeqRef`.
- Deduplicates stale/duplicate ball events (`seq <= lastSeqRef`).
- Detects sequence gaps (`seq > lastSeqRef + 1`), transitions to `resynchronizing`, fetches fresh authoritative `GET /api/matches/:id` snapshot, then resumes live stream.
- Exponential backoff reconnect (`0.5s` → `1s` → `2s` → `4s` → max `8s`) on unexpected disconnects; stops retrying on policy violation `1008`; closes cleanly on unmount or match change.
- Immediately applies post-ball scoreboard snapshot for snappy updates and triggers a serialized silent `fetchMatchDetail` refresh so batting/bowling scorecards, striker/non-striker, bowler, and transitions remain 100% backend-authoritative.

## 5. Exact Verification Results
- **Unit & Integration Tests (jsdom/Vitest):**
  - `npm run typecheck` (`tsc --noEmit`): **PASS** (0 errors)
  - `npm test -- --run`: **PASS** (`3` files, **`16 passed (16)`**, zero warnings)
  - `npm run build` (`tsc -b && vite build`): **PASS** (`dist/index.html 0.92 kB`, `index-DcAXjqnz.css 25.81 kB / gzip 5.89 kB`, `index-BUGzD6_n.js 278.40 kB / gzip 82.06 kB`)
  - Bundle secret scan: **`DIST_SECRET_SCAN_CLEAN`**
- **Live Backend Contract Smoke Test (`Origin: http://localhost:5173`):**
  - `GET /api/matches` → `200`, `Access-Control-Allow-Origin: http://localhost:5173`, `count=2` (incl. `demo`)
  - `GET /api/matches/demo` → `200`, `cycle=44`, `activeInnings=1`, `lastSeq=3154`, all required keys present
  - `WS /ws?matchId=demo&since=3154` (Origin `http://localhost:5173`) → received live `seq=3155`, `45/0`, `3.4 ov`, `commentary.source="template"`
- **Live Browser 6-Viewport Screenshots (`360px`–`1920px`):** **`PENDING / NOT EXECUTED`** (Chrome remote debugging unavailable on this machine; covered via Playwright in M19).

## 6. Known Limitations
- Live Chrome screenshots across all 6 viewports await Chrome remote debugging or Playwright (M19).
- Per-bowler maidens/wides/no-balls, FoW, and partnerships are omitted in M15 because `GET /api/matches/:id` does not expose them.
- Predictions, leaderboard, and fan chat UI (M16) and AI commentary/Ask/summary UI (M17) are intentionally **not started**.
