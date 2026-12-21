# Module 01 — Repository, Foundation, Docker & CI

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 21, 2026  

## 1. Objective
Establish the clean monorepo foundation (`backend/`, `frontend/`, `docker-compose.yml`, `.github/workflows/ci.yml`), isolated Python 3.13 environment with pinned dependencies, explicit CORS and environment validation, exact `GET /api/health`, minimal Vite + React + TS + Tailwind shell, and verified PostgreSQL 16 container connectivity.

## 2. Files Created / Updated
- Root: `.gitignore` (includes `*.tsbuildinfo`), `.env.example`, `docker-compose.yml`, `README.md`, `CHANGELOG.md`, `.github/workflows/ci.yml`
- Backend: `requirements.in`, `requirements.txt` (36 pinned packages, UTF-8 no-BOM LF), `pyproject.toml`, `Dockerfile` (`python:3.13-slim`, non-root user), `.dockerignore`, `app/__init__.py`, `app/core/__init__.py`, `app/core/config.py`, `app/core/logging.py`, `app/main.py`, `tests/__init__.py`, `tests/test_health.py`, `tests/test_db_connectivity.py`
- Frontend: `package.json`, `package-lock.json`, `vite.config.ts`, `tsconfig.json`, `tsconfig.app.json`, `tsconfig.node.json`, `index.html`, `src/main.tsx`, `src/index.css`, `src/vite-env.d.ts`, `src/lib/env.ts`, `src/App.tsx`, `src/App.test.tsx`, `src/test/setup.ts`
- Hygiene cleanup: untracked `frontend/tsconfig.app.tsbuildinfo` and `frontend/tsconfig.node.tsbuildinfo` and added `*.tsbuildinfo` to `.gitignore`.

## 3. Actual Verification Results (After WSL2 / Docker Desktop Enabled)
- **Docker Engine:** `29.8.2`
- **`docker compose up -d --build`:** Succeeded cleanly (`round2-backend` built, `round2_krikbuzz_pgdata` volume created).
- **PostgreSQL 16 container (`krikbuzz-postgres`):** `postgres:16-alpine` reached **`healthy`** (`StartedAt: 2026-12-21T07:21:13.17Z`).
- **Backend startup ordering (`krikbuzz-backend`):** Waited for `krikbuzz-postgres Healthy`, then started (`StartedAt: 2026-12-21T07:21:18.57Z`, ~5.4s later), reached **`healthy`**, logged `Database connectivity verified: PostgreSQL 16.16 on x86_64-pc-linux-musl`.
- **Live `/api/health` (`http://localhost:8000/api/health`):** HTTP **`200`**, exact body **`{"status":"ok"}`**.
- **Backend `ruff check app tests`:** Passed (`All checks passed!`).
- **Backend `pytest -v` (with `LIVE_POSTGRES_TEST_URL`):** **5 passed, 0 skipped, 1 Starlette deprecation warning** in `1.41s` (includes `test_live_postgresql_16_connectivity`).
- **Frontend `npm run typecheck`:** Passed.
- **Frontend `npm test -- --run` (Vitest):** **2 passed** (`src/App.test.tsx`).
- **Frontend `npm run build`:** Passed (`dist/index.html` 0.45 kB, CSS 8.76 kB, JS 225.80 kB, `1.57s`).
- **Frontend bundle secret scan:** Clean (zero backend secrets in `dist/`).
- **Docker Compose config (`docker compose config --quiet`):** Passed.
- **Git tracked-file & secret checks:** Clean (zero `.env`, `tsbuildinfo`, `node_modules`, `.venv`, `dist`, or API key patterns tracked).

## 4. Acceptance Criteria
- [x] Pinned reproducible Python 3.13 (`requirements.txt`) & Node (`package-lock.json`, CI uses `npm ci`)
- [x] `docker-compose.yml` with persistent `krikbuzz_pgdata` volume, `pg_isready` healthcheck, backend `service_healthy` dependency
- [x] Environment validation & `.gitignore` secret protection (`*.tsbuildinfo` added and untracked)
- [x] Configurable local ports (`POSTGRES_PORT`, `BACKEND_PORT`, `FRONTEND_PORT`)
- [x] Explicit CORS origins configured
- [x] `GET /api/health` returns exact HTTP 200 `{"status":"ok"}`
- [x] Frontend API/WS URLs configured via `VITE_API_URL` / `VITE_WS_URL`
- [x] Live PostgreSQL 16 Docker connectivity verified (`PostgreSQL 16.16`)
- [x] Backend lint/tests, frontend typecheck/tests/build, Compose validation, bundle & Git secret scans passed
- [x] Zero auth, DB schemas, cricket logic, or AI code implemented prematurely
- [x] Corrective Git checkpoint created for Module 01
