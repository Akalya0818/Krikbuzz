# Krikbuzz Live — Security Architecture & Controls

## 1. Password Security (Module 03)
- **Algorithm:** **Argon2id** (`argon2-cffi==25.1.0`, `Type.ID`), unique random salt per user.
- **Storage:** Encoded Argon2id hash only; plaintext passwords are never stored, returned, or logged.
- **Rehashing:** `needs_rehash()` hook encapsulated in `app/core/security.py` upgrades hashes transparently on successful login if parameters tighten in future.
- **Input bounds:** Signup enforces `min_length=8`, `max_length=128` (avoids arbitrary complexity rules that lead to predictable passwords, and blocks oversized-input Argon2 DoS).

## 2. Authentication & User-Enumeration Defense
- **JWT Standard:** `PyJWT==2.15.1`, explicit `algorithms=["HS256"]` allow-list.
- **Required Claims:** `sub` (UUID string), `iat`, `exp` (60-minute default lifetime), `iss`, `aud` — all validated on every protected request.
- **No role trust in JWT:** Authorization **always** loads the current `User` and `role` from PostgreSQL on every protected request; deleted users and forged/stale role claims are rejected immediately.
- **User-enumeration protection:** Unknown email and wrong password return the exact same generic HTTP `401` (`"Invalid email or password."`). Unknown-email logins execute a real dummy Argon2id verification so timing does not trivially distinguish missing accounts.
- **Strict request validation:** `extra="forbid"` rejects unknown fields (e.g., client-supplied `role: "admin"` returns HTTP `422`). Public signup always assigns `role="fan"`.
- **Headers:** Missing/malformed/expired/invalid credentials return HTTP `401` with `WWW-Authenticate: Bearer`; unauthorized role returns HTTP `403`.

## 3. Secrets & Environment Guardrails
- `JWT_SECRET` must be **>= 32 UTF-8 bytes** and non-placeholder in `APP_ENV=production`.
- Placeholder DB credentials and wildcard `*` CORS/WS origins are forbidden in `production`.
- `.env` is excluded by `.gitignore`; `.env.example` contains placeholders only.
- Frontend exposes strictly `VITE_`-prefixed public configuration (`envPrefix: "VITE_"`).

## 4. Administrator Bootstrap
- Runs only after PostgreSQL availability and migrations, and only when **both** `ADMIN_EMAIL` and `ADMIN_PASSWORD` are set.
- Partial config (only one set) fails startup validation loudly.
- Normalizes admin email; creates idempotently; **never** silently promotes an existing fan account; **never** overwrites an existing admin's password; **never** logs passwords or hashes.

## 5. Planned Controls (Upcoming Modules)
- **M05:** `POST /api/matches/{id}/simulate` requires DB-backed `admin` role (`401`/`403`/`404`/`200`), rejects arbitrary public ball outcomes, serializes via `SELECT ... FOR UPDATE`, and returns generic `500` on unexpected DB errors without leaking internals.
- **M07 (CORS vs WebSocket Origin Validation):** Browsers do **not** apply CORS preflight checks to WebSocket upgrades; instead they send an `Origin` header. `/ws` explicitly checks any supplied `Origin` against `WS_ALLOWED_ORIGINS` (closing unauthorized browsers with policy code **`1008`**) and forbids wildcard `*` in `production`, while permitting non-browser automated evaluation clients that omit `Origin`. Bounded live queues (`maxsize=256`) and send timeouts (`5s`) isolate slow consumers (`1013`).
- **M08:** Predictions require Bearer auth (`401`), reject extra/spoofed fields (`userId`/`role`/`points` → `422`), never leak other users' predictions via `predictions/me`, omit private emails from public leaderboard & WS events, and enforce global lock order (`match → cycle → innings`).
- **M09 (Fan Chat & Rate Limiting):**
  - `POST /api/matches/{id}/chat` requires DB-backed Bearer auth (`401`), enforces `extra="forbid"` (blocking spoofed `userId`/`role`/`name` → `422`), trims whitespace (`1..500` chars), and rejects null bytes / invalid control chars (`Cc` except `\n`/`\t`, `422`).
  - Rate limiting (`5` messages / `10s` per user per match → `429` + `Retry-After`) uses transaction-scoped PostgreSQL advisory locks (`pg_advisory_xact_lock` keyed on BLAKE2b hash of `match_id:user_id`) and PG server time (`func.now()`), surviving restarts and preventing concurrent bursts.
  - Messages are stored verbatim as plain text (no trusted HTML metadata; frontend must render as React text nodes to prevent XSS). Public history and WS payloads never expose `email`, `password_hash`, tokens, or `moderation_reason`.
  - **Explicit M09 limitation:** AI abuse moderation is **not** implemented yet; M09 persists `moderation_status='pending'`, `moderation_reason='m09_unmoderated_deferred_to_m10'` via a clean `ModerationHook` seam.
- **M10 (LLM Abstraction & Fail-Closed AI Moderation):**
  - `app/ai/provider.py` passes Gemini API keys strictly via `x-goog-api-key` header (never URL query strings) and Groq keys via `Authorization: Bearer` header; keys are never logged or leaked in errors.
  - `LLM_PROVIDER=fake` is forbidden in `APP_ENV=production`. Missing API keys on `groq`/`gemini` fail closed with HTTP **`503`** (never silently approving unmoderated chat).
  - Prompt-injection hygiene: untrusted chat text is serialized as a JSON payload (`{"message": "..."}`) with explicit system instructions to ignore embedded directives.
  - Two-short-transaction boundary: Tx 1 checks match (`404`) + advisory-locked rate limit (`429`, **0 LLM calls**); external HTTP call runs outside DB locks; Tx 2 re-verifies rate limit, persists `rejected` with **zero** outbox row (`422`), or atomically persists `approved` + `ws_outbox` (`201`). Rejected attempts still count toward the 5/10s cap to prevent LLM token-burn spam.
- **M11 (AI Live Commentary Grounding):**
  - Commentary is generated asynchronously from bounded verified `BallContextPacket` data with zero DB locks held during LLM HTTP calls.
  - Strict grounding validator rejects hallucinated boundaries/sixes, wickets/wrong dismissal types, extras, scores, overs, run counts, uninvolved squad players, and unknown proper nouns; rejected lines stay honestly labeled `source='template'` (`model=NULL`), never `'ai'`.
- **M12 (Grounded Ask the Match):**
  - `POST /api/matches/{id}/ask` remains public to satisfy the non-negotiable automated evaluation contract (`{"question"}` → `{"answer"}`), protected by strict Pydantic validation (`extra="forbid"`, max `300` chars, control-char rejection), zero SQL generation (typed SQLAlchemy `REPEATABLE READ READ ONLY` snapshot only), zero DB locks during LLM HTTP calls, untrusted JSON-delimited prompts ignoring embedded instructions, deterministic numeric/name/secret-leak validation (`verified: false` fallback), and fail-closed HTTP `503` without raw provider errors or keys.
- **M13 (AI Innings Summary):** Read-only `REPEATABLE READ` snapshot closed before external LLM call; strict validation rejects bad scores, targets, overs, unsupported stats, invented players, and prompt/secret leaks; falls back to verified deterministic `source='template'` (`model=NULL`) without leaking keys or raw provider errors. No private user fields exposed.

## 6. Frontend, PWA, Push, Voice & Production Controls (M14–M26)
- **XSS prevention:** Static scan confirmed zero uses of `dangerouslySetInnerHTML`, `innerHTML`, `outerHTML`, `eval()`, or `document.write` across `frontend/src/`. All chat messages, commentary, Ask answers, and summaries render as plain-text React JSX.
- **SQL & code injection prevention:** Static scan confirmed zero uses of `eval()`, `exec()`, `pickle`, `yaml.load()`, `shell=True`, or interpolated `text(f"...")` across `backend/app/`.
- **Service worker (`frontend/public/sw.js`):** Strict allowlist caches only versioned app shell and immutable same-origin `/assets/*`. Never caches non-`GET`, `Authorization`, `/api/*`, `/ws`, or cross-origin responses. Removes only `krikbuzz-*` caches.
- **Offline scorecard cache (`offlineCache.ts`):** Stores only public `MatchDetailResponse` (max 5 matches, 18 recent deliveries/innings). Never stores auth tokens, chat, predictions, or Ask answers.
- **Web Push privacy (M24):** Private VAPID key stays strictly server-side (`GET /api/push/config` and `/api/metrics` expose public/status metadata only). Subscriptions are ownership-scoped by authenticated `user_id`; list responses return masked `endpointHost` only. `notificationclick` restricts navigation strictly to validated same-origin `/matches/{matchId}`.
- **Voice privacy (M25):** Explicit user click required for mic (`Voice`) and TTS (`Read Answer Aloud`). Zero background listening, zero audio recording/uploads, zero transcript persistence, automatic abort/cancel on match switch or unmount. Honest vendor remote-processing disclaimer displayed.
- **Production hardening (M20):** Multi-stage non-root backend (`appuser`) and frontend (`nginx-unprivileged`), internal-only Postgres network in `docker-compose.prod.yml` / `docker-compose.multi.yml`, HTTP security headers (`nosniff`, `DENY`, `strict-origin-when-cross-origin`, `Permissions-Policy`), OpenAPI docs disabled when `APP_ENV=production`, and `JsonFormatter` secret redaction (`Bearer`, `sk-*`, `gsk_*`, `AIza*`).
- **Known limitations:**
  - `POST /api/matches/{id}/ask` and `POST /api/matches/{id}/innings/{n}/summary` are public per mandatory contract; add reverse-proxy/IP rate limiting before public launch to control LLM cost.
  - Real TLS termination, offsite `pg_dump` backups, and platform secret storage are required prior to public deployment.
  - **Responsible disclosure:** Replace with an official project security email before public launch (placeholder: `security@example.com`).
