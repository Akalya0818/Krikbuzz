# Module 00 — Preflight, Feasibility & Architecture

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 21, 2026  

## 1. Objective
Inspect the local machine, verify stack and hosting/LLM feasibility against real constraints, resolve highest-risk architectural invariants, lock the competition schedule (Dec 21–26, 2026), and initialize a clean Git repository documentation baseline.

## 2. Environment Inspection Results (Actual)
- **Workspace:** `c:\round2` (originally empty, no `.git`)
- **OS / Hardware:** Windows 11 Home (`10.0.26300`), **7.68 GB RAM**, 12 logical CPUs, **293.01 GB** free on `C:`
- **Git:** `2.54.0.windows.1` (identity configured)
- **Python:** Anaconda `3.13.9` (`pip 25.3`); `py` launcher has `3.14.2` (default) and `3.13`; `uv`/`poetry` absent
- **Node.js:** `v24.14.1`, `npm 11.11.0`, `npx 11.11.0`
- **Docker:** `29.8.2`, Compose `v5.6.0` (Docker Desktop installed, daemon currently stopped)
- **Local DB/CLI:** No local `psql`, `redis-server`, `k6`, `gh`, `flyctl`, `railway`, `render`, or `vercel`

## 3. Corrected Continuous Load & Cost Baseline (2.5s Cadence)
- **Simulation cadence:** 1 delivery every **2.5s** (`24/min`, `1,440/hr`, **`34,560/day`**, **`1,451,520` over 42 days** Dec 21, 2026 – Jan 31, 2027).
- **6-ball commentary micro-batches (15s max flush):** **`5,760 batches/day`** (`4.0 RPM`, `241,920` over 42 days).
- **Estimated commentary tokens:** ~410 in / ~195 out per batch = **`2.36M in / 1.12M out per day`**.
- **Estimated 42-day commentary cost (paid tier, minimal reasoning):**
  - Groq `openai/gpt-oss-20b`: **~\$0.51/day** (`~\$3.08` 6d build | **`~\$21.59`** 42d)
  - Gemini `gemini-2.5-flash-lite`: **~\$0.69/day** (`~\$4.11` 6d build | **`~\$28.79`** 42d)
  - Gemini `gemini-3.1-flash-lite`: **~\$2.28/day** (`~\$13.65` 6d build | **`~\$95.56`** 42d)
- **Storage requirement (zero historical ball deletion):** ~1.5 KB/ball × 34,560 ≈ **`51.8 MB/day`** → **`~2.18 GB` over 42 days**. Disqualifies 500 MB capped free DB tiers.
- **Free-tier LLM verdict:** Gemini Flash-Lite (~500 RPD) covers ~8.7% of a day at 5,760 batches/day; Groq free (100 RPD) covers ~1.7%. Paid quota or approved high-quota provider will be finalized in M10.
- **Hosting verdict:** Finalized no later than M07 early public deployment check. Free target: Oracle Always Free A1 VM (if capacity available). Lowest-cost reliable paid fallback: Fly.io 512 MB (\$3.69/mo) + Managed Postgres Developer (\$4.00/mo, 1–5 GB auto-grow) = \$7.69/mo (~**\$10.60–\$12.00** through Jan 31, 2027).

## 4. Critical Architectural Commitments
1. **Transactional outbox (`ws_outbox`)** publishes strictly in ascending `seq` order per match, including during retries (head-of-line retry prevents out-of-order leapfrogging).
2. **Historical replay backpressure:** Streamed in bounded DB chunks directly through each client's single writer task — healthy clients reconnecting after long absences are never disconnected by the 256-message live queue limit.
3. **Optional `cycle` on predictions:** First-party frontend always sends `cycle`. Legacy omission ambiguity is documented in `API_CONTRACT.md`.
4. **Zero-gap transitions:** Innings and cycle transitions complete within the 2.5s tick cadence (`<= 3s`).
5. **Single authoritative write path:** Simulator and admin `/simulate` share the same `SELECT ... FOR UPDATE` transactional service.
6. **Mandatory vs Bonus separation:** Bonus features (M22–M25) only begin after mandatory M00–M21 pass.

## 5. Acceptance Criteria
- [x] Local tooling and hardware inspected accurately.
- [x] 2.5s cadence math (`34,560/day`, `1,451,520/42d`, `5,760 batches/day`) corrected across all docs.
- [x] No-deletion replay storage rule, outbox ordering, chunked replay backpressure, optional `cycle`, and transition cadence documented.
- [x] Fresh Git repository initialized with Module 00 commit.
- [x] Zero application code prematurely implemented.
