# Module 03 — Authentication & Server-Side Roles

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 21, 2026  

## 1. Objective
Implement Argon2id password hashing, HS256 JWT Bearer authentication, strict request/response schemas, PostgreSQL-backed role authorization (`fan` | `admin`), idempotent env-based admin bootstrap, and exact mandatory auth endpoints.

## 2. Files Created / Updated
- Backend: `app/core/config.py`, `app/core/security.py`, `app/schemas/__init__.py`, `app/schemas/auth.py`, `app/api/__init__.py`, `app/api/deps.py`, `app/api/auth.py`, `app/services/__init__.py`, `app/services/bootstrap.py`, `app/main.py`, `requirements.in`, `requirements.txt`
- Tests: `tests/test_auth.py`
- Config / Infra: `.env.example`, `docker-compose.yml`
- Docs: `API_CONTRACT.md`, `SECURITY.md`, `REQUIREMENTS_TRACEABILITY.md`, `PROGRESS.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/modules/module-03.md`

## 3. Security Decisions
- **Argon2id (`argon2-cffi==25.1.0`, `Type.ID`)** with unique per-user salts and encapsulated `needs_rehash()` hook.
- **Timing / enumeration defense:** Generic identical HTTP `401` (`"Invalid email or password."`) on unknown email or wrong password, with real dummy Argon2id verify on missing email.
- **PyJWT (`2.15.1`) HS256:** Requires `sub`, `iat`, `exp` (60m), `iss`, `aud`; explicit `algorithms=["HS256"]`; zero role claim trusted in token — `get_current_user` loads fresh `User` & `role` from PostgreSQL on every request.
- **Strict Pydantic `extra="forbid"`:** Client-supplied `role` rejected with HTTP `422`. Public signup always creates `role="fan"`.
- **Admin bootstrap:** Fails validation if only one of `ADMIN_EMAIL`/`ADMIN_PASSWORD` is set; refuses silent fan promotion; never overwrites existing admin password; never logs password/hash.
- **Production guardrails:** Rejects placeholder `JWT_SECRET` or `< 32` UTF-8 bytes in `production`.

## 4. Actual Verification Results (Live PostgreSQL 16.16 + Running Container)
- **`ruff check app tests alembic/env.py`:** `All checks passed!` *(switched FastAPI deps to `Annotated[T, Depends(...)]` to resolve `B008`)*
- **`pytest -v` (with `LIVE_POSTGRES_TEST_URL`):** **`17 passed, 0 skipped, 1 Starlette deprecation warning`** in `3.63s`
  - Partial bootstrap rejection & weak/placeholder prod `JWT_SECRET` rejection PASSED
  - Argon2id unique salts for identical passwords PASSED
  - Signup/login normalization, `extra="forbid"` (`role` -> `422`), no password/hash leak, identical generic `401` on wrong pw / unknown email PASSED
  - Duplicate (exact, mixed-case, whitespace) & concurrent signup (`[200, 409]`) PASSED
  - Missing/malformed/bad-sig/expired/wrong-iss/wrong-aud JWT (`401` + `WWW-Authenticate: Bearer`), deleted-user token (`401`), fan rejected by `require_admin` (`403`), forged `role='admin'` claim rejected (`403`) PASSED
  - Admin bootstrap creation, idempotency (password not overwritten), admin accepted (`200`), silent fan promotion refused (`RuntimeError`) PASSED
- **Live Docker Container (`krikbuzz-backend`, rebuilt & `healthy`):**
  - `GET /api/health` → `200 {"status":"ok"}`
  - `POST /api/auth/signup` (extra `role: "admin"`) → `422`
  - `POST /api/auth/signup` (mixed-case + whitespace email) → `200` (normalized, no password field)
  - `POST /api/auth/signup` (duplicate) → `409`
  - `POST /api/auth/login` (valid) → `200` (no password field)
  - `POST /api/auth/login` (wrong pw / unknown email) → `401` / `401`, `WWW-Authenticate: Bearer`, `SameBody=True`
  - `GET /api/auth/me` (valid) → `200` `{"id":"...","email":"smoke.m03@example.com","name":"Smoke Fan","role":"fan"}`
  - `GET /api/auth/me` (missing token) → `401`, `WWW-Authenticate: Bearer`
  - Smoke test user deleted afterward (`users_after_cleanup = 0`).
