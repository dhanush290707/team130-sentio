# Sentio

**AI-Powered Early Warning System for Student Wellbeing**  
ServiceNow Co-Innovation Day — **Track 02: Early Warning System**  
Target User: **University Student Wellbeing Coordinator**

---

## Getting Started (Team Setup)

### Option A: Single-Step Docker Setup (Recommended)

Teammates only need **Git** and **Docker Desktop** installed.

1. **Clone the repository and create `.env`:**
   ```bash
   git clone <repository-url>
   cd WellSync
   cp .env.example .env
   ```
   *(Fill in `NVIDIA_API_KEY` in `.env` if needed; `SERVICENOW_MODE=mock` and the Docker PostgreSQL `DATABASE_URL` work out of the box.)*

2. **Start the entire stack (PostgreSQL + Backend + Frontend) in one command:**
   ```bash
   docker compose up --build
   ```
   - **Frontend (Vite):** http://localhost:5173
   - **Backend (FastAPI):** http://localhost:8000
   - **PostgreSQL:** `localhost:5433` (user/pass/db: `sentio` / `sentio` / `sentio`; internal Docker network uses `db:5432`)

   *(To stop: `docker compose down`. If you add new Python or npm packages, re-run `docker compose up --build`.)*

---

### Option B: Manual Local Setup (Without Docker)

1. **Prerequisites:** Git, Python 3.13, Pipenv (`pip install pipenv`), Node.js (LTS) & npm.
2. **Environment Variables:**
   ```bash
   cp .env.example .env
   ```
   Fill in `NVIDIA_API_KEY`, `DATABASE_URL`, and keep `SERVICENOW_MODE=mock` for local development.
3. **Backend & AI/ML (Pipenv):**
   ```bash
   pipenv install
   pipenv shell
   ```
4. **Frontend (once Vite is initialized):**
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

### Create Your Feature Branch

Before making changes, pull the latest `main` and create a branch for your module (see [Development Guide](docs/DEVELOPMENT_GUIDE.md) for ownership and conventions):

```bash
git checkout main
git pull origin main
git checkout -b feat/<your-area>-<topic>
```

---

## Overview

Universities face rising mental-health referrals and fragmented support across departments, leading to long appointment waitlists and delayed intervention. **Sentio** helps Student Wellbeing Coordinators spot students who may need help *before* crisis by combining anomaly detection, NLP signal extraction, RAG-grounded LLM insights, and automated ServiceNow workflows.

## Architecture

- **Frontend (`frontend/`):** React, JavaScript, Vite, HTML, CSS, Recharts, Lucide Icons. Communicates exclusively with the FastAPI backend via REST APIs.
- **Backend (`backend/`):** Python, FastAPI, Pydantic, PostgreSQL. Invokes AI/ML, NLP, RAG, and ServiceNow modules directly via Python function calls.
- **AI/ML & Integrations (`backend/ml/`, `nlp/`, `rag/`, `integrations/`):**
  - Scikit-learn & Isolation Forest (Pandas, NumPy)
  - Hugging Face Transformers
  - FAISS vector store + NVIDIA NIM Nemotron
  - ServiceNow REST APIs & Flow Designer
- **Dependency Management:** Pipenv
- **Deployment:** Render

## Directory Structure

```text
Sentio/
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── assets/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   ├── hooks/
│   │   └── styles/
│   └── README.md
│
├── backend/
│   ├── routes/
│   ├── models/
│   ├── schemas/
│   ├── services/
│   ├── database/
│   ├── ml/
│   ├── nlp/
│   ├── rag/
│   ├── integrations/
│   │   ├── nvidia/
│   │   └── servicenow/
│   ├── data/
│   │   ├── synthetic/
│   │   └── knowledge_base/
│   ├── tests/
│   └── README.md
│
├── docs/
│   ├── PROJECT_SPECIFICATION.md
│   ├── API_CONTRACT.md
│   ├── MODULE_CONTRACT.md
│   ├── REQUIREMENTS.md
│   └── DEVELOPMENT_GUIDE.md
│
├── Pipfile
├── Pipfile.lock
├── .env
├── .env.example
├── .gitignore
└── README.md
```

## Documentation

- [Requirements](docs/REQUIREMENTS.md) — Competition scenario, track selection, and user requirements
- [Project Specification](docs/PROJECT_SPECIFICATION.md) — System overview and architecture
- [API Contract](docs/API_CONTRACT.md) — Frontend–Backend REST API contract (placeholder)
- [Module Contract](docs/MODULE_CONTRACT.md) — Backend–AI/ServiceNow Python interface contract (placeholder)
- [Development Guide](docs/DEVELOPMENT_GUIDE.md) — Module ownership, conventions, and Git workflow
