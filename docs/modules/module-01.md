# Module 01 — Repository, Foundation, Docker & CI

**Status:** `BLOCKED` *(Docker Desktop cannot start because WSL2 is not installed on Windows 11 Home; live PostgreSQL 16 connectivity verification is pending user fix)*  
**Target Date:** Dec 21, 2026  

## 1. Objective
Establish the clean monorepo foundation (`backend/`, `frontend/`, `docker-compose.yml`, `.github/workflows/ci.yml`), isolated Python 3.13 environment with pinned dependencies, explicit CORS and environment validation, exact `GET /api/health`, minimal Vite + React + TS + Tailwind shell, and verified PostgreSQL 16 container connectivity.

## 2. Files Created
- Root: `.gitignore`, `.env.example`, `docker-compose.yml`, `README.md`, `CHANGELOG.md`, `.github/workflows/ci.yml`
- Backend: `requirements.in`, `requirements.txt` (36 pinned packages, UTF-8 no-BOM LF), `pyproject.toml`, `Dockerfile` (`python:3.13-slim`, non-root user), `.dockerignore`, `app/__init__.py`, `app/core/__init__.py`, `app/core/config.py`, `app/core/logging.py`, `app/main.py`, `tests/__init__.py`, `tests/test_health.py`, `tests/test_db_connectivity.py`
- Frontend: `package.json`, `package-lock.json`, `vite.config.ts`, `tsconfig.json`, `tsconfig.app.json`, `tsconfig.node.json`, `index.html`, `src/main.tsx`, `src/index.css`, `src/vite-env.d.ts`, `src/lib/env.ts`, `src/App.tsx`, `src/App.test.tsx`, `src/test/setup.ts`

## 3. Actual Verification Results
- **Backend `ruff check app tests`:** Passed (`All checks passed!`)
- **Backend `pytest -v`:** **4 passed, 1 skipped** (`test_live_postgresql_16_connectivity` skipped because Docker Postgres is unavailable)
- **Frontend `npm run typecheck`:** Passed
- **Frontend `npm test -- --run`:** **2 passed** (`src/App.test.tsx`)
- **Frontend `npm run build`:** Passed (`tsc -b && vite build`, `dist/index.html` 0.45 kB, CSS 8.76 kB, JS 225.80 kB, 3.68s) *(fixed initial TS2580 `process` error in `vite.config.ts` using Vite `loadEnv`)*
- **Frontend bundle secret scan:** Clean (zero backend secrets in `frontend/dist/`)
- **Docker Compose config (`docker compose config --quiet`):** Passed
- **Live PostgreSQL 16 connectivity (Docker):** **BLOCKED** — `docker info` returned `Error response from daemon: Docker Desktop is unable to start`. `wsl --status` confirmed: `The Windows Subsystem for Linux is not installed.` On Windows 11 Home, Docker Desktop Linux containers require WSL2 (cannot be installed/rebooted without Administrator action).

## 4. Acceptance Criteria Status
- [x] Pinned reproducible Python 3.13 (`requirements.txt`) & Node (`package-lock.json`, CI uses `npm ci`)
- [x] `docker-compose.yml` with persistent `krikbuzz_pgdata` volume, `pg_isready` healthcheck, backend `service_healthy` dependency
- [x] Environment validation (rejects `*` origins and placeholder DB creds in production) & `.gitignore` secret protection
- [x] Configurable local ports (`POSTGRES_PORT`, `BACKEND_PORT`, `FRONTEND_PORT`)
- [x] Explicit CORS origins configured
- [x] `GET /api/health` returns exact HTTP 200 `{"status":"ok"}`
- [x] Frontend API/WS URLs configured via `VITE_API_URL` / `VITE_WS_URL`
- [x] Zero auth, DB schemas, cricket logic, or AI code implemented prematurely
- [ ] **Live PostgreSQL 16 Docker connectivity verified** *(BLOCKED by missing WSL2 on host)*
- [x] Git checkpoint created for Module 01 foundation (awaiting live Postgres rerun to close M01)

## 5. How to Unblock
- **Option A (Recommended):** Open PowerShell **as Administrator**, run `wsl --install`, reboot Windows, launch Docker Desktop until engine is green, and notify me to run `docker compose up -d --build` + live PostgreSQL 16 pytest verification.
- **Option B (Alternative if WSL2 is unavailable):** Install native Windows PostgreSQL 16 (or approve a temporary free remote PG 16 dev DB), then verify `LIVE_POSTGRES_TEST_URL`.
