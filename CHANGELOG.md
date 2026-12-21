# Changelog

All notable changes to Krikbuzz Live are documented here.

## [0.1.0] — 2026-12-21 (Module 01)
### Added
- Monorepo layout (`backend/`, `frontend/`, `.github/workflows/ci.yml`).
- Isolated Python 3.13 backend foundation with pinned `requirements.txt`, `pydantic-settings` validation, structured JSON logging, request-ID middleware, explicit CORS origins, and `GET /api/health` returning `{"status":"ok"}`.
- Docker Compose configuration for persistent PostgreSQL 16 (`krikbuzz_pgdata`), DB healthcheck, and backend startup dependency check (`service_healthy`).
- Minimal React 19 + TypeScript + Vite + Tailwind CSS v4 frontend reading `VITE_API_URL` / `VITE_WS_URL` and checking live `/api/health`.
- GitHub Actions CI running backend `ruff` + `pytest`, frontend `npm ci` + typecheck + Vitest + production build, and `docker compose config --quiet`.
- Configurable ports and `.env.example` / `.gitignore` secret protection.

## [0.0.1] — 2026-12-21 (Module 00)
### Added
- Fresh Git repository initialization and architecture/feasibility documentation baseline (`PROGRESS.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `REQUIREMENTS_TRACEABILITY.md`, `API_CONTRACT.md`, `AI_USAGE.md`, `docs/modules/module-00.md`).
