# Sentio

**AI-Powered Early Warning System for Student Wellbeing**  
ServiceNow Co-Innovation Day — **Track 02: Early Warning System**  
Target User: **University Student Wellbeing Coordinator**

---

## Getting Started (Team Setup)

Follow these steps to set up the project locally.

### 1. Prerequisites

Make sure you have the following installed:

- **Git**
- **Python 3.13**
- **Pipenv** (`pip install pipenv`)
- **Node.js (LTS)** & **npm** (for Frontend development)

### 2. Clone the Repository

```bash
git clone <repository-url>
cd WellSync
```

### 3. Configure Environment Variables

Create your local `.env` file from the template:

```bash
cp .env.example .env
```

Open `.env` and fill in your credentials (never commit `.env` to Git):

- `NVIDIA_API_KEY` — Your NVIDIA NIM API key (ask the team lead if needed)
- `DATABASE_URL` — Your local or shared PostgreSQL connection string
- `SERVICENOW_MODE=mock` — Keep as `mock` for local development unless testing a live ServiceNow instance

### 4. Backend & AI/ML Setup (Pipenv)

Install Python dependencies and activate the virtual environment from the project root:

```bash
pipenv install
pipenv shell
```

*(If you don't want to enter a subshell, prefix commands with `pipenv run <command>`.)*

### 5. Frontend Setup

Once `frontend/` is initialized with Vite (`package.json`), install Node dependencies with:

```bash
cd frontend
npm install
npm run dev
```

### 6. Create Your Feature Branch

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
