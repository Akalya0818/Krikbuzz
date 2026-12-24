# Module 24 — Web Push Notifications & Match Alerts

**Status:** `APPROVED` (commit `915594c`)  
**Target Date:** Dec 25, 2026 *(optional bonus module)*  

## 1. Architecture & Security
- **PostgreSQL authoritative tables (`backend/app/db/models.py`, migration `m24_push_notifications.py`):**
  - `push_subscriptions` (user-owned, unique `endpoint`, `ON DELETE CASCADE`)
  - `notification_preferences` (global, `wickets`, `innings_complete`, `match_complete`, `muted_matches` JSONB)
  - `notification_jobs` (idempotent `idempotency_key`, retry backoff, `max_attempts=3` → `dead_letter`, minimal non-sensitive payload)
- **Strict ownership & privacy:**
  - `POST`/`DELETE`/`GET /api/push/subscriptions` require Bearer auth and enforce `user_id` ownership (`403` on cross-user endpoint update, `404` on cross-user delete).
  - `GET /api/push/subscriptions` returns masked `endpointHost` only (never returns `p256dh`, `auth`, or full endpoints).
  - `GET /api/push/config` and `GET /api/metrics` never expose `VAPID_PRIVATE_KEY`.
  - Push endpoints must use `https://` (or `localhost`/`127.0.0.1` for local tests).
- **Honest provider abstraction:** `PushProvider` protocol with `DisabledPushProvider` default when `PUSH_ENABLED=false` / VAPID keys are unconfigured (never fakes external delivery!).
- **Service worker (`frontend/public/sw.js`):** Handles `push` and `notificationclick` safely, validates `matchId` via `SAFE_MATCH_ID_RE`, restricts navigation strictly to same-origin `/matches/{matchId}`, and preserves 100% of M23 offline allowlist rules.
- **Explicit opt-in UI (`NotificationSettingsCard.tsx`):** Never requests permission on mount; only prompts after clicking **Enable Match Alerts**; supports `default`, `granted`, `denied`, and unsupported browsers; stores no push keys in `localStorage`.

## 2. Verification Results (Honest Status Breakdown)
| Check | Status | Result |
|---|---|---|
| Backend `ruff check` (all M24 files) | **PASS** | `All checks passed!` |
| Backend `pytest -q` (non-PG, incl. `test_push.py`) | **PASS** | **58 passed** (`45` PG16 tests skipped — Docker Desktop stopped) |
| Frontend `npm run typecheck` | **PASS** | `tsc --noEmit` — 0 errors |
| Frontend `npm test -- --run` (Vitest) | **PASS** | **8/8 files, 51/51 tests passed** (`4.20s`) |
| Frontend `npm run build` + `dist/` secret scan | **PASS** | Completed cleanly (`task-1845`) |
| Alembic migration execution on live PG 16 | **BLOCKED** | Docker Desktop daemon not running |
| Real external browser/device Web Push delivery | **NOT EXECUTED** | Requires public HTTPS origin + configured VAPID keys + `pywebpush` provider |

## 3. Limitations & Production Requirements
- Real external delivery requires configuring `PUSH_ENABLED=true`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, and `VAPID_SUBJECT` on an HTTPS host, plus wiring a concrete VAPID sender implementing `PushProvider` (e.g., `pywebpush`).
- External delivery semantics are conservative best-effort at-least-once (no false exactly-once claim).
