# Sentio — Render Deployment & Database Setup Guide

## 1. Local PostgreSQL Setup (Optional for Local Dev)

If `DATABASE_URL` is unset, the backend uses a local SQLite fallback (`backend/data/sentio_local.db`) for zero-config development. To use PostgreSQL locally:

1. Create a database (e.g., `sentio`):
   ```bash
   createdb sentio
   ```
2. Set `DATABASE_URL` in `.env`:
   ```dotenv
   DATABASE_URL=postgresql://postgres:<password>@localhost:5432/sentio
   ```
3. Run Alembic migrations:
   ```bash
   pipenv run alembic upgrade head
   ```

---

## 2. Render Deployment Configuration

- **Runtime:** Python 3.13
- **Build Command:**
  ```bash
  pip install -r requirements.txt
  ```
- **Pre-Deploy / Start Command:**
  ```bash
  alembic upgrade head && uvicorn backend.main:app --host 0.0.0.0 --port $PORT
  ```
- **Health Check Path:** `/api/health`

### Required Render Environment Variables

| Variable | Value / Notes |
| :--- | :--- |
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | Render PostgreSQL Internal Database URL |
| `CORS_ORIGINS` | Your deployed Render frontend URL (comma-separated) |
| `NVIDIA_API_KEY` | Your NVIDIA NIM API key |
| `NVIDIA_BASE_URL` | `https://integrate.api.nvidia.com/v1` |
| `NVIDIA_MODEL` | `nvidia/nemotron-3.5-lightning-30b-a3b` |
| `SERVICENOW_MODE` | `mock` *(required for public demo)* |
| `ALLOW_LIVE_SERVICENOW` | `false` *(prevents public visitors from hitting a live PDI)* |
| `ENABLE_LOCAL_TRANSFORMER` | `false` *(keeps memory well under Render's 512MB limit)* |
