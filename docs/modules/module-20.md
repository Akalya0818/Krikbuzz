# Module 20 — Production Deployment & Observability

**Status:** `APPROVED` (commit `866553e`)  
**Target Date:** Dec 24, 2026  

## 1. Objective
Prepare Krikbuzz Live for production deployment without provisioning any public cloud resources: multi-stage non-root Docker images, production Nginx SPA serving, separated `docker-compose.prod.yml`, readiness & lightweight metrics endpoints, HTTP security headers, log secret redaction, production OpenAPI lockdown, and a complete operational guide (`DEPLOYMENT.md`).

> **Important:** **Zero** public infrastructure, cloud accounts, domains, or paid resources were created or provisioned.

## 2. Files Created & Modified
- **Created:**
  - `backend/.dockerignore`
  - `frontend/Dockerfile` (multi-stage `node:22-alpine` → `nginxinc/nginx-unprivileged:1.27-alpine`)
  - `frontend/nginx.conf` (SPA fallback, gzip, immutable `/assets/`, `no-cache` `index.html`, security headers, `/healthz`)
  - `frontend/.dockerignore`
  - `docker-compose.prod.yml` (internal-only Postgres, required `${VAR:?...}` secrets, `127.0.0.1` binds, healthchecks, `stop_grace_period: 20s`)
  - `backend/tests/test_observability.py`
  - `docs/modules/module-20.md`
- **Modified:**
  - `backend/Dockerfile` (multi-stage wheels build, non-root `appuser`, `HEALTHCHECK`, `--workers 1`, `--proxy-headers`, `--timeout-graceful-shutdown 15`)
  - `backend/app/core/config.py` (`metrics_enabled`, `security_headers_enabled`)
  - `backend/app/core/logging.py` (`redact_secrets` for `Bearer`, `sk-*`, `gsk_*`, `AIza*`)
  - `backend/app/main.py` (`_ping_database`, `GET /api/health/ready`, `GET /api/metrics`, security headers, HTTP access logs, production `docs_url=None`/`redoc_url=None`/`openapi_url=None`)
  - `.env.example`, `DEPLOYMENT.md`, `PROGRESS.md`, `CHANGELOG.md`, `REQUIREMENTS_TRACEABILITY.md`, `docs/modules/module-19.md`
- **Untouched:** local `docker-compose.yml`, all DB migrations, all mandatory API contracts (`GET /api/health` remains exact `{"status":"ok"}`).

## 3. Verification Results (Honest Status Breakdown)
| Check | Status | Result |
|---|---|---|
| `docker compose -f docker-compose.prod.yml config --quiet` | **PASS** | `PROD_COMPOSE_VALID` |
| `docker compose -f docker-compose.yml config --quiet` | **PASS** | `DEV_COMPOSE_VALID` |
| Backend `ruff check` + `pytest -v` | **PASS** (non-PG) | `All checks passed!`; **51 passed, 45 skipped** (`LIVE_POSTGRES_TEST_URL` skipped — Docker Desktop stopped) |
| Frontend `dist/` secret scan | **PASS** | `DIST_SECRET_SCAN_CLEAN` |
| Live Docker image build, container startup, PG16 readiness, graceful shutdown | **BLOCKED** | Docker Desktop daemon (`dockerDesktopLinuxEngine`) not running |
| M19 blocked-test recovery (45 PG16 pytest + `E2E_LIVE_BACKEND=true` Playwright) | **BLOCKED** | Docker Desktop daemon not running; tests remain intact and un-skipped |
| Public cloud deployment | **NOT EXECUTED** | Explicitly prohibited without separate approval |

## 4. Security & Operational Highlights
- Production rejects wildcard origins, placeholder DB passwords, short/placeholder `JWT_SECRET`, and `LLM_PROVIDER=fake`.
- PostgreSQL publishes zero host ports in `docker-compose.prod.yml`.
- `/api/health/ready` checks PostgreSQL only — external LLM outages never falsely mark core readiness down.
- `/api/metrics` and `/api/health/realtime` expose non-sensitive operational diagnostics only (recommend restricting at reverse proxy in public deployments).
- Reverse-order graceful shutdown releases all PostgreSQL advisory locks within `20s`.

## 5. Deployment Prerequisites Before Go-Live
1. Explicit user approval to provision Fly.io (or chosen host) + managed PostgreSQL 16.
2. Start Docker Desktop locally to run the blocked M19/M20 live Docker build, 45 PG16 pytest tests, and `E2E_LIVE_BACKEND=true` Playwright run.
3. Supply real `JWT_SECRET`, `POSTGRES_PASSWORD`, `CORS_ORIGINS`, `WS_ALLOWED_ORIGINS`, `VITE_API_URL`, `VITE_WS_URL`, and optional `GROQ_API_KEY`/`GEMINI_API_KEY` via platform secret manager.
