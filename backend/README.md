# Sentio — Backend

Monolithic Python + FastAPI backend serving REST APIs to the frontend and invoking AI/ML, NLP, RAG, and ServiceNow modules via direct Python function calls.

## Ownership

- **Developer 2 (Backend):** `routes/`, `models/`, `schemas/`, `services/`, `database/`
- **Developer 3 (AI/ML & ServiceNow):** `ml/`, `nlp/`, `rag/`, `integrations/`, `data/`
- **Shared:** `tests/`

## Tech Stack

- **Web & API:** Python, FastAPI, Pydantic
- **Database:** PostgreSQL
- **AI/ML & NLP:** Scikit-learn (Isolation Forest), Pandas, NumPy, Hugging Face Transformers
- **LLM & RAG:** NVIDIA NIM (Nemotron), FAISS
- **Workflow Automation:** ServiceNow REST APIs and Flow Designer
- **Dependency Management:** Pipenv

## Directory Structure

- `routes/` — FastAPI route handlers
- `models/` — Database ORM models
- `schemas/` — Pydantic request/response schemas
- `services/` — Core business logic and orchestration
- `database/` — Database connection and session management
- `ml/` — Anomaly detection and risk scoring models (Isolation Forest, Scikit-learn)
- `nlp/` — Text processing and sentiment/wellbeing signal extraction (Hugging Face Transformers)
- `rag/` — Retrieval-Augmented Generation index and retrieval (FAISS)
- `integrations/nvidia/` — NVIDIA NIM Nemotron client
- `integrations/servicenow/` — ServiceNow REST API client and Flow Designer triggers
- `data/synthetic/` — Synthetic student wellbeing datasets
- `data/knowledge_base/` — University support resources and policy documents for RAG
- `tests/` — Unit and integration tests

> **Note:** This directory is currently scaffolded for initialization. Implementation will begin after contracts in `docs/API_CONTRACT.md` and `docs/MODULE_CONTRACT.md` are agreed upon.
