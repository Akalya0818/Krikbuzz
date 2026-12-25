# KrikBuzz Live

A mobile-first, real-time cricket match centre with grounded AI commentary, Q&A, innings summaries, over predictions, live leaderboard, moderated fan chat, optional Redis multi-instance scaling, installable PWA offline scorecard, opt-in Web Push alerts, and browser-native Voice Ask the Match.

Built for the **India AI Open 2026** (Full Stack Developer – Build track).

## Status
Modules **M00–M27** are complete locally and verified against live PostgreSQL 16.16, real Redis 7.4.12 (two-instance Pub/Sub), and real Google Chrome Playwright E2E. See [FINAL_COMPLETION_REPORT.md](FINAL_COMPLETION_REPORT.md), [POST_ROADMAP_VERIFICATION.md](POST_ROADMAP_VERIFICATION.md), and [PROGRESS.md](PROGRESS.md).

## Core Features
- **Deterministic Cricket Engine (M04):** Pure, immutable Python scoring engine (runs, wides, no-balls, byes, leg-byes, wickets, overs formatting, strike rotation, chase targets, seeded RNG).
- **Always-Live `demo` Simulator (M05):** Continuous 6-over innings loop (`2.5s` cadence, PG advisory lock, monotonic `seq`, atomic outbox persistence, restart recovery).
- **REST & Race-Free WebSocket Streaming (M06–M07):** Snapshot-consistent match APIs, streaming high-water-mark replay (`GET /api/matches/{id}/balls?since=<seq>`), and `/ws?matchId=<id>&since=<seq>` with single-writer fan-out, slow-client isolation (`1013`), and ball-only cursor semantics.
- **Auth & RBAC (M03):** Argon2id hashing, HS256 JWT, DB-backed roles, dummy timing guard, env-based admin bootstrap.
- **Predictions, Leaderboard & Moderated Chat (M08–M10):** Global lock ordering (`match → cycle → innings`), idempotent `10/3/0` settlement, sequential tie-break leaderboard, PG advisory-locked `5 msg / 10s` chat rate limiting, and fail-closed AI moderation (`Groq`/`Gemini`).
- **Grounded AI Suite (M11–M13):** Micro-batched commentary worker (`template` vs `ai`), Ask the Match (`REPEATABLE READ` evidence packet + validator), and idempotent 3-highlight innings summaries.
- **Night Stadium Frontend (M14–M18):** Dark-first React 19 + TypeScript + Tailwind v4 SPA, live match centre, engagement UI, AI insights, focus traps, keyboard tabs, skeletons, offline banner, and sanitized errors.
- **QA, Prod Config & Observability (M19–M21):** Cross-cutting API contract tests, Playwright E2E + 6-viewport Chrome checks, multi-stage non-root Docker/Nginx, `docker-compose.prod.yml`, `/api/health/ready`, `/api/metrics`, security headers, JSON secret redaction, and 50-client WS/HTTP load harness.
- **Bonus Enhancements (M22–M25):** Optional Redis Pub/Sub cross-instance WS bridge, zero-dep installable PWA with stale-labeled offline scorecard, opt-in Web Push alerts with reversible migration, and browser-native Voice Ask the Match.

## Technology Stack
- **Backend:** Python 3.13, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, PostgreSQL 16, Native WebSockets, Argon2id, PyJWT, httpx, Ruff, Pytest.
- **Frontend:** React 19, TypeScript 5.8, Vite 6, Tailwind CSS v4, Vitest, React Testing Library, Playwright (dev).
- **Optional Scaling:** Redis 7 Pub/Sub (`REDIS_ENABLED=false` by default).

## Quick Local Setup

### 1. Environment
```powershell
Copy-Item .env.example .env
```
Replace placeholders as needed. Never commit `.env` or real API keys.

### 2. PostgreSQL 16 & Backend (Docker Compose)
```powershell
docker compose up -d --build
```
- Liveness: `http://localhost:8000/api/health` → `{"status":"ok"}`
- Readiness: `http://localhost:8000/api/health/ready` → `{"status":"ready","database":"ok","redis":"disabled"}`
- Production-like local stack: `docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build` (see [DEPLOYMENT.md](DEPLOYMENT.md))
- Two-instance scaling stack: `docker compose -f docker-compose.multi.yml up -d --build`

### 3. Backend (Local Python 3.13 venv)
```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\pytest.exe -v
```
*(Set `LIVE_POSTGRES_TEST_URL` when PostgreSQL 16 is running to execute the 45 live DB integration tests.)*

### 4. Frontend (Vite + React)
```powershell
cd frontend
npm ci
npm run dev
```
Verification commands:
```powershell
npm run typecheck
npm test -- --run
npm run build
npm run test:e2e
```

## Known Limitations & Remaining External Steps
- **No public deployment provisioned yet** (Fly.io preferred pending explicit approval).
- **No GitHub remote push performed yet** (awaiting user approval).
- **No local `GROQ_API_KEY` / `GEMINI_API_KEY` configured**; AI moderation (`POST /chat`) and Ask (`POST /ask`) correctly fail closed with HTTP `503`. Set either key in `.env` (and `COMMENTARY_WORKER_ENABLED=true` for live commentary upgrades).
- **Real external Web Push (`VAPID_*`) & physical device microphone/install tests** were not executed.

## Documentation Index
- [FINAL_COMPLETION_REPORT.md](FINAL_COMPLETION_REPORT.md) · [POST_ROADMAP_VERIFICATION.md](POST_ROADMAP_VERIFICATION.md) · [SUBMISSION.md](SUBMISSION.md) · [WALKTHROUGH.md](WALKTHROUGH.md)
- [ARCHITECTURE.md](ARCHITECTURE.md) · [SECURITY.md](SECURITY.md) · [DEPLOYMENT.md](DEPLOYMENT.md)
- [API_CONTRACT.md](API_CONTRACT.md) · [DATABASE_DESIGN.md](DATABASE_DESIGN.md) · [DECISIONS.md](DECISIONS.md)
- [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md) · [PROGRESS.md](PROGRESS.md) · [CHANGELOG.md](CHANGELOG.md) · [AI_USAGE.md](AI_USAGE.md)
