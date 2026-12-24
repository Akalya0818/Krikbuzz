# Module 19 — Contract Tests, Integration & Playwright E2E

**Status:** `APPROVED` (commit `3e0498a`)  
**Target Date:** Dec 24, 2026  

## 1. Objective
Establish repeatable verification across Krikbuzz Live via cross-cutting backend API contract tests, real Google Chrome Playwright E2E journeys (`A`–`F`), and **real 6-viewport browser verification** (`360px`, `390px`, `768px`, `1024px`, `1440px`, `1920px`) with screenshot artifacts.

## 2. Test Coverage Inventory
- **Existing Backend Suites (13 files, 88 total tests collected with new contract tests):**
  - `test_health.py`, `test_cricket_engine.py`, `test_db_connectivity.py`, `test_schema_constraints.py`, `test_auth.py`, `test_simulator.py`, `test_match_apis.py`, `test_websocket_hub.py`, `test_predictions.py`, `test_chat.py`, `test_ai_moderation.py`, `test_ai_commentary.py`, `test_ask.py`, `test_summaries.py`, plus scripts `load_test_ws.py` and `benchmark_llm_moderation.py`.
- **Added in M19:**
  - `backend/tests/test_api_contracts.py` (18 parameterized/contract tests): OpenAPI route coverage for all mandatory M01–M18 endpoints, `/api/health` + `X-Request-ID`, Bearer `401` + `WWW-Authenticate` enforcement on protected routes, strict Pydantic `extra="forbid"` / length `422` validation, and query/path bound checks (`since`, `limit`, `innings_no`).
  - `frontend/playwright.config.ts` (uses installed Google Chrome via `channel: "chrome"`, `baseURL: http://127.0.0.1:4173`, `webServer: vite preview`, `timeout: 60_000`, trace on retry, screenshot on failure).
  - `frontend/e2e/krikbuzz.spec.ts` (7 Playwright tests covering Journeys A–F + 6 viewports + Auth modal viewport bounds + mobile menu Escape check; supports `E2E_LIVE_BACKEND=true` when Docker backend is running, deterministic route/WS mocks otherwise).

## 3. Actual Executed Results
| Suite / Check | Status | Exact Output |
|---|---|---|
| Backend `pytest -v` (with `test_api_contracts.py`, Docker stopped) | **PASS** (non-PG) / **BLOCKED** (PG16) | **43 passed, 45 skipped** (`LIVE_POSTGRES_TEST_URL` skipped because Docker Desktop daemon was stopped; those 45 PG16 tests passed in M08–M13 checkpoints) |
| Frontend `npm run typecheck` | **PASS** | `tsc --noEmit` — 0 errors |
| Frontend `npm test -- --run` (Vitest) | **PASS** | **6/6 files, 42/42 tests passed** (`e2e/**` excluded in `vite.config.ts`) |
| Frontend `npm run build` | **PASS** | `tsc -b && vite build` clean (`dist/assets/index-*.js` ~344 kB) |
| Playwright `npm run test:e2e` (real Google Chrome, mocked contract mode) | **PASS** | **7/7 passed** (Journeys A–F + 6 viewports: `360`, `390`, `768`, `1024`, `1440`, `1920` px) |
| Live-backend E2E (`E2E_LIVE_BACKEND=true`) | **BLOCKED** | Docker Desktop daemon not running (`dockerDesktopLinuxEngine` unavailable); requires user launching Docker Desktop to run against live PG16 + FastAPI |

## 4. Six Viewport Verification Results (Real Google Chrome)
| Viewport | Result | Overflow Check (`scrollWidth <= innerWidth + 1`) | Screenshot Artifact (gitignored) |
|---|---|---|---|
| `360x800` (mobile) | **PASS** | PASS (zero horizontal overflow; mobile nav Escape + Auth modal fit verified) | `frontend/test-results/viewports/match-centre-360-mobile.png`, `auth-modal-360-mobile.png` |
| `390x844` (mobile) | **PASS** | PASS | `frontend/test-results/viewports/match-centre-390-mobile.png` |
| `768x1024` (tablet) | **PASS** | PASS | `frontend/test-results/viewports/match-centre-768-tablet.png` |
| `1024x768` (desktop sm) | **PASS** | PASS | `frontend/test-results/viewports/match-centre-1024-desktop-sm.png` |
| `1440x900` (desktop) | **PASS** | PASS (Auth modal fit verified) | `frontend/test-results/viewports/match-centre-1440-desktop.png`, `auth-modal-1440-desktop.png` |
| `1920x1080` (wide desktop) | **PASS** | PASS | `frontend/test-results/viewports/match-centre-1920-desktop-wide.png` |

## 5. Visual Polish Fixes Found by Real Screenshots
1. `frontend/src/components/chat/ChatPanel.tsx`: added `flex-wrap` on header row so `"Fan Chat"` no longer truncates to `"Fan..."` next to the `AI MODERATED` pill at `360px`.
2. `frontend/src/components/predictions/PredictionCard.tsx` & `ChatComposer.tsx`: added `whitespace-nowrap shrink-0` so `Sign in to predict` and `Sign in to chat` remain crisp single-line buttons on desktop.
3. `frontend/src/components/match/MatchCentre.test.tsx`: added deterministic `waitFor` before reading `MockWebSocket.instances[0]`.

## 6. Dependencies & Scope Notes
- Added **`@playwright/test`** (`devDependencies` only, explicitly authorized in M19) to run real browser E2E checks using the machine's existing Google Chrome binary (`channel: "chrome"` — avoided flaky 316 MiB CDN Chromium download).
- Zero production backend code modified (`backend/app/` untouched).
- Zero `demo` match data mutated.
- Screenshot/trace outputs stored under `frontend/test-results/` (added to `.gitignore`).

## 7. Known Limitations / Deferred Checks
- **Docker Desktop was stopped** during M19 execution: live PostgreSQL 16 `pytest` (45 tests) and `E2E_LIVE_BACKEND=true` Playwright run are honestly marked **`BLOCKED`** rather than passing. Once Docker Desktop is started, run:
  - `LIVE_POSTGRES_TEST_URL=postgresql+psycopg://... pytest`
  - `E2E_LIVE_BACKEND=true npm run test:e2e`
- Live Groq/Gemini LLM provider tests remain pending local API credentials.
