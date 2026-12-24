# KrikBuzz Live — Competition Submission Dossier

**Competition:** India AI Open 2026 — Full Stack Developer (Build Track)  
**Repository State:** Local Git history through **Module 26** (no public deployment URL provisioned yet).

## 1. Short Description
**KrikBuzz Live** is a mobile-first, real-time cricket match centre featuring an always-running deterministic simulator, race-free WebSocket ball streaming with sequence replay, over-runs predictions, live sequential tie-break leaderboard, AI-moderated fan chat, grounded AI live commentary, Ask the Match Q&A, 3-highlight innings summaries, optional Redis multi-instance fan-out, installable PWA offline scorecard, opt-in Web Push alerts, and browser-native Voice Ask the Match.

## 2. Problem Statement
Live sports fan apps commonly suffer from flaky WebSocket recovery, inconsistent client-side scoring math, hallucinated AI commentary/stats, unmoderated chat abuse, and unusable offline views. KrikBuzz Live solves these with PostgreSQL-authoritative state, a pure immutable scoring engine, transactional outbox ordering, strict evidence grounding, and fail-closed AI safety.

## 3. Key Differentiators
1. **Zero LLM math & strict factual grounding:** Pure Python scoring engine (`backend/app/cricket/`) computes all stats; LLM outputs are validated deterministically against authoritative PostgreSQL `REPEATABLE READ` snapshots.
2. **At-least-once recovery + ball-only cursor:** Transactional `ws_outbox` + `REPLAYING → DRAINING → LIVE` single-writer WebSocket hub + client deduplication guarantee zero silent skips or false gaps across interleaved `chat`/`commentary`/`prediction_settled`/`leaderboard` lanes.
3. **Fail-closed AI safety:** Missing LLM keys or outages return honest HTTP `503` (never silently approving unmoderated chat or fabricating answers). Template fallbacks are explicitly labeled `Template` vs `AI`.
4. **Honest production readiness:** Non-root multi-stage Docker images, `nginx-unprivileged`, internal-only PG 16, `/api/health/ready`, `/api/metrics`, security headers, JSON secret redaction, and full runbook ([DEPLOYMENT.md](DEPLOYMENT.md)).

## 4. Technology Stack
- **Frontend:** React 19, TypeScript 5.8, Vite 6, Tailwind CSS v4, native PWA (`manifest.webmanifest` + `sw.js`), Web Speech API.
- **Backend:** Python 3.13, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, native WebSockets, Argon2id, PyJWT, httpx.
- **Data / Scaling:** PostgreSQL 16 (authoritative) + optional Redis 7 Pub/Sub (`REDIS_ENABLED=false` default).
- **QA:** Pytest, Ruff, Vitest, React Testing Library, Playwright (real Google Chrome across 6 viewports), Python 50-client load harness.

## 5. Actual Verification Evidence (Honest Status)
| Area | Status | Evidence |
|---|---|---|
| Backend lint (`ruff check app tests`) | **PASS** | `All checks passed!` |
| Backend non-PG unit/contract/observability/Redis/push tests | **PASS** | **58 passed** |
| Backend PG16 integration tests (45 tests) | **BLOCKED** | Skipped — Docker Desktop daemon currently stopped |
| Frontend `typecheck` + `vitest --run` + `vite build` | **PASS** | `0` errors; **9/9 files, 58/58 tests**; clean `dist/` |
| Frontend prod dependency audit (`npm audit --omit=dev`) | **PASS** | `0` production vulnerabilities |
| Static XSS/SQLi & secret scans | **PASS** | Zero dangerous sinks; zero tracked `.env`; `DIST_SECRET_SCAN_CLEAN` |
| Playwright E2E + 6-viewport Chrome (`360`–`1920px`) | **PASS** (mocked) | **7/7 passed** in M19 with PNG artifacts; live-backend E2E `BLOCKED` |
| 50-client WS & HTTP load (`load_test_m21.py`) | **PASS** (in-process) | `1,000/1,000` ok, P99 `14.62 ms`, `1,284.5 RPS`, `0` errors |
| 2-instance Redis bridge (`test_redis_bridge.py`) | **PASS** (in-process) | Scenarios A–F pass; `50` clients `1,000/1,000` ok, P99 `6.46 ms` |
| Public hosting / live LLM keys / real device push & mic | **NOT EXECUTED** | Not provisioned / not configured locally |

## 6. Recommended 3-Minute Demo Walkthrough Sequence
1. **Home & Live Health** (`/`) → API Online badge and Night Stadium shell.
2. **Matches & Live Match Centre** (`/matches` → `/matches/demo`) → Live scoreboard, ball timeline (`Template` vs `AI`), batting/bowling scorecards, `ArrowLeft`/`ArrowRight` innings tabs, `Stream Connected` badge.
3. **Auth Modal** → Sign up fan account (`Argon2id` + `HS256` JWT), focus trap & Escape restore.
4. **Predictions & Leaderboard** → Lock upcoming over (explicit `cycle`), illegal-ball lock explanation, sequential tie-break standings (`/leaderboard`).
5. **Moderated Fan Chat** → Plain-text XSS safety, `5 / 10s` `429` cooldown, honest `503` fail-closed state when unkeyed.
6. **Grounded AI Insights** → Commentary timeline, Ask the Match (text + optional Voice mic/TTS), 3-highlight Innings Summary.
7. **PWA Offline & Match Alerts** → Stale-labeled offline scorecard fallback, opt-in Web Push preferences card.
8. **Observability & Architecture** → `/api/health`, `/api/health/ready`, `/api/metrics`, `DEPLOYMENT.md`, `docker-compose.prod.yml`.
