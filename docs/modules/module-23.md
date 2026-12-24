# Module 23 — Progressive Web App & Offline Scorecard

**Status:** `APPROVED` (commit `b72de9c`)  
**Target Date:** Dec 25, 2026 *(optional bonus module)*  

## 1. PWA Technology & Architecture
- **Zero-dependency native PWA:** Valid W3C `manifest.webmanifest`, original Night Stadium PNG icons (`192x192`, `512x512`, `512x512` maskable), explicit security-allowlist `sw.js`, bounded `localStorage` scorecard cache (`offlineCache.ts`), and `usePwa` lifecycle hook.
- **No unnecessary npm dependencies added** — `frontend/package.json` and `frontend/package-lock.json` are untouched.

## 2. Files Created & Modified
- **Created:**
  - `frontend/public/manifest.webmanifest`
  - `frontend/public/sw.js`
  - `frontend/public/icons/icon-192.png`, `icon-512.png`, `icon-maskable-512.png`
  - `frontend/src/lib/offlineCache.ts`
  - `frontend/src/hooks/usePwa.ts`
  - `frontend/src/lib/pwa.test.tsx`
  - `docs/modules/module-23.md`
- **Modified:**
  - `frontend/index.html` (manifest, icons, description)
  - `frontend/nginx.conf` (`no-cache` for `/sw.js` and `/manifest.webmanifest`)
  - `frontend/src/layouts/AppShell.tsx` (accessible update banner + optional `Install App` button)
  - `frontend/src/pages/MatchCentrePage.tsx` (public snapshot save, stale offline fallback banner, offline empty state, auto-revalidate on `online`)
  - `PROGRESS.md`, `CHANGELOG.md`, `REQUIREMENTS_TRACEABILITY.md`, `docs/modules/module-22.md`
- **Backend changes:** **None** (`ZERO_BACKEND_MODIFICATIONS`).

## 3. Caching & Security Guarantees
- **Service worker (`sw.js`):** caches ONLY versioned shell (`krikbuzz-shell-v1`) and same-origin immutable static assets (`krikbuzz-assets-v1`). Explicitly bypasses non-`GET`, `Authorization` headers, `/api/*`, `/ws`, and cross-origin requests. Cleans only obsolete `krikbuzz-*` caches. Never force-reloads during active play; waits for explicit `SKIP_WAITING` from the user.
- **Offline scorecard cache (`offlineCache.ts`):** stores ONLY public `MatchDetailResponse` + `savedAt` ISO timestamp (max `5` matches, last `18` deliveries per innings). Refuses to overwrite a newer `lastSeq` with an older snapshot. Handles `QuotaExceededError` gracefully. Never stores auth tokens, chat messages, predictions, or Ask AI answers.
- **Honest UI freshness:** Offline fallback displays explicit **`Offline snapshot (stale — not live)`** banner with `Last synced` timestamp and forces `Disconnected` badge (never fakes `"Stream Connected"`).

## 4. Verification Results (Honest Status Breakdown)
| Check | Status | Result |
|---|---|---|
| `npm run typecheck` | **PASS** | `tsc --noEmit` — 0 errors |
| `npm test -- --run` (Vitest) | **PASS** | **7/7 files, 48/48 tests passed** (`3.96s`) |
| `npm run build` | **PASS** | `tsc -b && vite build` clean (`dist/assets/index-*.js` 348.07 kB, `867ms`) |
| Built PWA asset check (`dist/`) | **PASS** | `sw.js`, `manifest.webmanifest`, `icon-192.png`, `icon-512.png`, `icon-maskable-512.png` all present |
| Bundle secret scan (`dist/`) | **PASS** | `DIST_SECRET_SCAN_CLEAN` |
| Backend regression (`pytest -q`, non-PG) | **PASS** | **54 passed, 45 skipped** (Docker Desktop stopped) |
| M22 live Redis multi-container verification | **BLOCKED** | Docker Desktop daemon not running (`dockerDesktopLinuxEngine` unavailable) |
| Real mobile device install test / Lighthouse PWA score | **NOT EXECUTED** | Not run on a physical device; Lighthouse not installed |
