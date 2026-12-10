# Sentio — Development Guide

## 1. Module Ownership

Three developers work independently on clearly separated directories:

| Developer | Role | Owned Paths |
| :--- | :--- | :--- |
| **Developer 1** | Frontend | `frontend/` |
| **Developer 2** | Backend | `backend/routes/`, `backend/models/`, `backend/schemas/`, `backend/services/`, `backend/database/` |
| **Developer 3** | AI/ML & ServiceNow | `backend/ml/`, `backend/nlp/`, `backend/rag/`, `backend/integrations/`, `backend/data/` |
| **Shared** | Coordination & Docs | `docs/`, `backend/tests/`, `Pipfile`, `Pipfile.lock`, `.env.example`, `.gitignore`, `README.md` |

### Integration Boundaries

- **Frontend ↔ Backend:** Exclusively via FastAPI REST APIs defined in `docs/API_CONTRACT.md`.
- **Backend ↔ AI/ML & ServiceNow:** Exclusively via Python function calls defined in `docs/MODULE_CONTRACT.md`.
- **No Microservices:** Keep everything within the single FastAPI backend and React frontend.

---

## 2. Environment Setup

- **Python:** Managed with **Pipenv** (`Pipfile` / `Pipfile.lock`, Python 3.13).
  - Install dependencies: `pipenv install`
  - Run commands: `pipenv run <command>`
- **Environment Variables:** Copy `.env.example` to `.env` and fill in local values. Never commit `.env` or paste credentials into code or docs.
- **ServiceNow Mock Mode:** Keep `SERVICENOW_MODE=mock` during local development unless testing against a live ServiceNow instance.

---

## 3. Development Conventions

- Keep functions small, modular, and typed (Python type hints & Pydantic schemas in backend).
- Do not modify files outside your owned directories without coordinating with the owner.
- Update `docs/API_CONTRACT.md` or `docs/MODULE_CONTRACT.md` before changing any cross-boundary interface.
- Keep generated model artifacts (`.pkl`, `.joblib`, `.faiss`, etc.) out of Git (already listed in `.gitignore`).

---

## 4. Git Collaboration Guidelines

- Create feature branches from `main` using descriptive names:
  - `feat/frontend-<topic>`
  - `feat/backend-<topic>`
  - `feat/ai-<topic>` or `feat/servicenow-<topic>`
- Never commit `.env`, virtual environments, `node_modules/`, `__pycache__/`, or model binaries.
- Open small, focused pull requests and request review from affected module owners when touching shared files or contracts.
