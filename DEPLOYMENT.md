# Krikbuzz Live — Deployment Notes & Production Planning

> **Provisioning status:** No public hosting resources have been created or billed yet. **Fly.io** is the preferred reliable staging/final option pending explicit approval.

## Fly.io Managed Postgres Developer Connection Budget
- **Managed Postgres Developer limit:** **20 direct connections**.
- **Dedicated long-lived advisory-lock connections (always held when enabled):**
  - Simulator leader lock (`202612210005`): **1 connection**
  - Outbox dispatcher leader lock (`202612210007`): **1 connection**
  - Commentary worker leader lock (`202612210011`, opt-in via `COMMENTARY_WORKER_ENABLED=true`): **1 connection**
- **Local dev pool (unchanged):** `DB_POOL_SIZE=8`, `DB_MAX_OVERFLOW=8` (max 16).
- **Proposed Fly.io production pool (safely below 20 total):**
  - `DB_POOL_SIZE=6`
  - `DB_MAX_OVERFLOW=6` (max **12** app connections + **3** advisory locks when commentary worker is enabled = **15** worst-case < **20**, leaving **5** connections headroom for Alembic migrations, health probes, and ops inspection!).
- **Application RAM (256 MB vs 512 MB):** Measured idle+simulator Docker container footprint in M08:
  - `krikbuzz-backend`: **`69.67 MiB`** (`69.27 MiB` pre-rebuild)
  - `krikbuzz-postgres`: **`60.56 MiB`** (`60.7 MiB` pre-rebuild)
  - Decision: Well under `160 MiB` today; re-measure after M10–M13 (AI HTTP clients/jobs) and M21 (50-client load). Keeping **512 MB** (`\$3.69/mo`) as the recommended safe Fly.io VM size for GC/concurrency headroom.
- **Maintenance rule:** Set `SIMULATOR_ENABLED=false` during migrations/maintenance. Never run `alembic downgrade` against live demo history.
