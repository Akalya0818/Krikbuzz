# Krikbuzz Live — Production Deployment & Operations Guide

> **Provisioning status:** **NO public hosting resources have been created, deployed, or billed.**  
> **Fly.io** is the preferred reliable staging/final target pending explicit user approval.

---

## 1. Environments Compared
| Mode | Files Used | Purpose |
|---|---|---|
| **Local Development** | `docker-compose.yml` + `npm run dev` | Hot-reload dev workflow against PG 16 (`localhost:5432`, `:8000`, `:5173`). |
| **Local Production-Like** | `docker-compose.prod.yml` + `.env.prod` | Multi-stage non-root Docker images (`postgres`, `backend`, `nginx-unprivileged` frontend on `127.0.0.1:8080`). |
| **Public Production** *(NOT provisioned)* | Hosting platform + managed PG 16 + TLS proxy | HTTPS/WSS public domain with secrets in platform secret store. |

---

## 2. Prerequisites
- Docker Engine / Docker Desktop with Compose v2.
- Strong random secrets generated locally (never committed):
  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```
- Optional LLM credentials (`GROQ_API_KEY` or `GEMINI_API_KEY`). Without keys, core cricket/auth/predictions/leaderboard work normally while AI moderation (`POST /chat`) and Ask (`POST /ask`) fail closed (`503`).

---

## 3. Required Production Environment Variables
Copy `.env.example` to `.env.prod` (gitignored) and replace every placeholder:
- **Required (Compose fails fast if omitted):** `POSTGRES_PASSWORD`, `JWT_SECRET` (≥ 32 random bytes), `CORS_ORIGINS`, `WS_ALLOWED_ORIGINS`, `VITE_API_URL`, `VITE_WS_URL`.
- **Recommended:** `APP_ENV=production`, `LOG_LEVEL=INFO`, `DB_POOL_SIZE=6`, `DB_MAX_OVERFLOW=6`, `METRICS_ENABLED=true`, `SECURITY_HEADERS_ENABLED=true`, `OUTBOX_MATCH_ID=demo`.
- **Optional:** `ADMIN_EMAIL` + `ADMIN_PASSWORD` (both or neither), `GROQ_API_KEY` / `GEMINI_API_KEY`, `LLM_PROVIDER` (`groq` or `gemini`; `fake` is rejected in production), `COMMENTARY_WORKER_ENABLED`.
- **Connection Budget (Fly.io Managed Postgres Developer = 20 max):** `DB_POOL_SIZE=6` + `DB_MAX_OVERFLOW=6` = 12 max app connections + up to 3 dedicated advisory-lock connections (simulator `202612210005`, outbox `202612210007`, commentary `202612210011`) = **15 worst-case < 20** (5 headroom for migrations/probes).

---

## 4. Production Image Build
```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod build
```
- **Backend:** Multi-stage `python:3.13-slim`, non-root `appuser`, single `uvicorn` worker (required while WebSocket hub is in-memory; multi-worker scaling is M22 Redis bonus), `--proxy-headers`, `--timeout-graceful-shutdown 15`.
- **Frontend:** Multi-stage `node:22-alpine` (`npm ci && npm run build`) → `nginxinc/nginx-unprivileged:1.27-alpine` on port `8080`, SPA fallback, gzip, immutable `/assets/` cache, `no-cache` `index.html`, security headers.

---

## 5. Database Initialization & Migrations
Never run `alembic downgrade` on live demo history. Set `SIMULATOR_ENABLED=false` during major migrations:
```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d postgres
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm backend alembic upgrade head
```

---

## 6. Startup & Verification
```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d
```
Verify:
- **Liveness:** `GET http://127.0.0.1:8000/api/health` → `200 {"status":"ok"}`
- **Readiness (DB only):** `GET http://127.0.0.1:8000/api/health/ready` → `200 {"status":"ready","database":"ok"}` (`503` if PG down; unaffected by LLM outage)
- **Realtime Diagnostics:** `GET http://127.0.0.1:8000/api/health/realtime`
- **Lightweight Metrics:** `GET http://127.0.0.1:8000/api/metrics` (request counts, 4xx/5xx, avg latency, uptime, WS connections, leadership flags)
- **Frontend Health:** `GET http://127.0.0.1:8080/healthz` → `200 ok`

---

## 7. Log Inspection
All backend logs are single-line structured JSON with `timestamp`, `level`, `logger`, `message`, and `request_id` (`X-Request-ID`). Bearer tokens and API-key patterns (`sk-*`, `gsk_*`, `AIza*`) are automatically redacted.
```bash
docker compose -f docker-compose.prod.yml logs -f --tail=100 backend
```

---

## 8. Backup & Restore
```bash
# Backup
docker compose -f docker-compose.prod.yml exec -T postgres \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom > backup_$(date +%Y%m%d_%H%M%S).dump

# Restore into a clean target database
cat backup_YYYYMMDD_HHMMSS.dump | docker compose -f docker-compose.prod.yml exec -T postgres \
  pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner
```
Never delete historical ball events from `deliveries` (breaks complete sequence replay).

---

## 9. Rollback Procedure
1. Pause simulator if rolling back a schema-sensitive release (`SIMULATOR_ENABLED=false`).
2. Re-tag/deploy the previous known-good backend/frontend image digests.
3. Restart `backend` and `frontend` and confirm `/api/health/ready` returns `200`.
4. Only restore a DB backup if a forward migration was irreversible and corrupted data.

---

## 10. Graceful Shutdown
```bash
docker compose -f docker-compose.prod.yml down
```
Backend lifespan shuts down in reverse dependency order (`commentary_worker` → `simulator` → `outbox_dispatcher` → `ws_hub.shutdown()`), releasing PostgreSQL advisory locks cleanly within `stop_grace_period: 20s`.

---

## 11. Secret Rotation
- **`JWT_SECRET`:** Rotate in secret store, restart backend (existing tokens expire immediately — fans re-authenticate).
- **`POSTGRES_PASSWORD`:** Update role password in PG, update secret store, restart backend.
- **`GROQ_API_KEY` / `GEMINI_API_KEY`:** Replace in secret store, restart backend, verify `/api/matches/demo/ask`, revoke old key in provider dashboard.

---

## 12. Security Hardening Summary
- Production disables `/docs`, `/redoc`, and `/openapi.json`.
- `Settings` rejects wildcard CORS/WS origins, placeholder DB passwords, placeholder/short `JWT_SECRET` (<32 bytes), and `LLM_PROVIDER=fake` in `production`.
- HTTP security headers (`nosniff`, `DENY`, `strict-origin-when-cross-origin`, `Permissions-Policy`) applied on both FastAPI and Nginx.
- PostgreSQL stays internal-only in `docker-compose.prod.yml` (zero host ports published).
- Non-root runtime users in both backend (`appuser`) and frontend (`nginx-unprivileged`).
- **Remaining production notes:** Put TLS termination (HTTPS/WSS) in front of `127.0.0.1:8000` / `:8080`, restrict `/api/metrics` and `/api/health/realtime` at the reverse proxy if desired, and set up automated offsite `pg_dump` schedules once a host is approved.

---

## 13. Troubleshooting Common Startup Failures
| Symptom | Likely Cause | Action |
|---|---|---|
| `ValidationError: Placeholder JWT_SECRET` | `APP_ENV=production` with dev secret | Generate a 48-byte secret with `secrets.token_urlsafe(48)` |
| `ValidationError: Wildcard '*' origins` | `CORS_ORIGINS` or `WS_ALLOWED_ORIGINS` contains `*` | Set explicit `https://` origin list |
| `/api/health/ready` returns `503` | PG unreachable or wrong credentials | Check `postgres` healthcheck and `DATABASE_URL` |
| `POST /chat` or `/ask` returns `503` | Missing `GROQ_API_KEY`/`GEMINI_API_KEY` | Expected fail-closed behavior; configure key if AI features needed |
| Frontend bundle points to `localhost:8000` | Built without `VITE_API_URL`/`VITE_WS_URL` args | Rebuild frontend passing `--build-arg VITE_API_URL=...` |
