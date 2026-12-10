# Sentio

**AI-Powered Early Warning System for Student Wellbeing**  
ServiceNow Co-Innovation Day — **Track 02: Early Warning System**  
Target User: **University Student Wellbeing Coordinator**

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
