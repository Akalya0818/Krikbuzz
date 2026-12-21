# Krikbuzz Live

Mobile-first, real-time cricket match centre with grounded AI commentary, Q&A, predictions, and moderated fan chat — built for the **India AI Open 2026** (Full Stack Developer – Build track).

## Status
Currently at **Module 01 (Foundation, Docker & CI)**. See [PROGRESS.md](PROGRESS.md) for the live module status.

## Repository Structure
- `backend/` — FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL 16 (Python 3.13)
- `frontend/` — React 19 + TypeScript + Vite + Tailwind CSS + Vitest
- `docs/modules/` — Per-module specifications and completion records
- `.github/workflows/ci.yml` — Automated lint, test, build (`npm ci`), and Compose validation

## Quick Local Setup

### 1. Environment
```powershell
Copy-Item .env.example .env
```
Adjust `POSTGRES_PORT`, `BACKEND_PORT`, or `FRONTEND_PORT` in `.env` if any port conflicts locally. Never commit `.env`.

### 2. PostgreSQL 16 & Backend (Docker Compose)
```powershell
docker compose up -d --build
```
- Backend health: `http://localhost:8000/api/health` → `{"status":"ok"}`
- Stop containers (keeps DB volume): `docker compose down`

### 3. Backend (Local Python 3.13 venv)
```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\pytest.exe -v
```

### 4. Frontend (Vite + React)
```powershell
cd frontend
npm ci
npm run dev
```
Verify:
```powershell
npm run typecheck
npm test -- --run
npm run build
```

## Documentation
- [ARCHITECTURE.md](ARCHITECTURE.md)
- [API_CONTRACT.md](API_CONTRACT.md)
- [DECISIONS.md](DECISIONS.md)
- [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md)
- [PROGRESS.md](PROGRESS.md)
- [AI_USAGE.md](AI_USAGE.md)
