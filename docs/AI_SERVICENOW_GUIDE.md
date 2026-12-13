# Sentio — AI/ML & ServiceNow Architecture Guide

> **Competition Disclaimer:** Sentio is a competition prototype for **Track 02 — Early Warning System** (ServiceNow Co-Innovation Challenge). It is **not** a clinically validated system, does not diagnose mental-health conditions, and never initiates support actions without explicit human coordinator approval.

---

## 1. AI/ML Pipeline & ServiceNow Workflow

### AI Early Warning Pipeline

```mermaid
flowchart LR
    A["Synthetic Student Data"] --> B["Rule-Based Engine"]
    A --> C["Isolation Forest (ML Demo)"]
    A --> D["NLP Feedback Analyzer"]
    D --> E["FAISS Vector Retrieval"]
    E --> F["NVIDIA Nemotron (RAG)"]
    B --> G["Explainable Alert Engine"]
    C --> G
    D --> G
    F --> G
    G --> H["Coordinator Review (Pending Approval)"]
```

### ServiceNow Workflow (Human-in-the-Loop)

```mermaid
sequenceDiagram
    participant C as Wellbeing Coordinator
    participant BE as FastAPI Backend
    participant SN as ServiceNow Module (Mock/Live)
    participant FD as ServiceNow Flow Designer

    C->>BE: Approves Explainable Alert
    BE->>SN: create_support_task(approved_by_coordinator=True)
    SN->>FD: Create x_2345835_sentio_support_task (u_correlation_id)
    FD->>FD: Route to assigned department group & set state=2
    BE->>SN: get_support_task_status / sync_support_task
    SN-->>BE: Updated status, assignment_group & follow-up notes
```

---

## 2. Technology Choices (Competition Evaluation Summary)

| Technology | Role in Sentio | Why It Was Chosen |
| :--- | :--- | :--- |
| **Transparent Rule Engine** | Primary early-warning detection | Auditable, deterministic thresholds (repeated requests, >7-day delays, explicit difficulties, consent-based engagement drops). |
| **Scikit-learn Isolation Forest** | Unsupervised operational anomaly demo | Surfaces unusual operational/engagement patterns separately from wellbeing judgments without needing labeled crisis data. |
| **Hugging Face Transformers + Lightweight Fallback** | Voluntary feedback analysis | Extracts explicit concerns and requested assistance; lazy-loaded with a low-memory fallback for Render deployment. |
| **FAISS + TF-IDF** | University knowledge base retrieval | Fast, <5 MB RAM vector similarity search across department support policies and resources. |
| **NVIDIA NIM (Nemotron 3.5 Lightning 30B-A3B)** | Summarization & grounded recommendations | Cloud-hosted LLM via OpenAI-compatible SDK with strict JSON validation, prompt-injection delimiters, and deterministic fallback. |
| **ServiceNow REST API & Flow Designer** | Actionable department routing | Bridges early-warning insights to real departmental workflows in Mock (public demo) or Live (PDI) mode. |

---

## 3. Module Breakdown

- **Synthetic Dataset (`backend/data/synthetic_generator.py`, `demo_scenarios.py`):** Reproducible (`seed=42`) cohort of 50 synthetic students across 12 university departments with 8-week chronological `weekly_observations` (`week_date`, `attendance_rate`, `lms_activity`, `assignment_completion_rate`, `academic_performance`, `observation_available`, `consent_status`), plus 7 interactive demo scenarios (`sustained_engagement_decline`, `temporary_fluctuation`, `repeated_requests`, `unresolved_request`, `resource_access_difficulty`, `academic_difficulties`, `normal`).
- **Historical Analysis & Rule Engine (`backend/ml/historical_analysis.py`, `rule_engine.py`, `anomaly_detector.py`):** Individual baseline computation ignoring missing observations; `RULE_CONSENT_ENGAGEMENT_CHANGE` requires `>= 4` observed weeks and `>= 2` consecutive declining weeks (filtering out temporary 1-week fluctuations); `IsolationForest` trained on 6 operational features and persisted via `joblib` (`backend/ml/artifacts/isolation_forest.joblib`).
- **NLP Pipeline (`backend/nlp/feedback_analyzer.py`):** Normalizes text, extracts explicit concerns & requested departments, and provides contextual sentiment (optional Hugging Face `distilbert` when `ENABLE_LOCAL_TRANSFORMER=true`, defaulting to lightweight fallback).
- **Nemotron Client (`backend/integrations/nvidia/nemotron_client.py`):** Uses `NVIDIA_API_KEY`, `NVIDIA_BASE_URL`, `NVIDIA_MODEL` with 15s timeout, 1 retry, Pydantic validation, and deterministic fallback.
- **RAG Engine (`backend/rag/retriever.py`):** Indexes `backend/data/knowledge_base/university_resources.json` in FAISS `IndexFlatIP`; returns empty list + safe fallback if no resource meets `min_score=0.05`.
- **Explainable Engine (`backend/ml/explainable_engine.py`):** Clearly separates `student_reported_facts`, `rule_based_observations`, `ml_demonstration_results`, and `ai_generated_recommendations`. Always sets `human_review_status="pending_coordinator_review"`.
- **ServiceNow Client (`backend/integrations/servicenow/client.py`):** Identical interface for `SERVICENOW_MODE=mock` and `SERVICENOW_MODE=live` targeting scoped table `x_2345835_sentio_support_task`, enforcing `approved_by_coordinator=True`, persistent `u_correlation_id` deduplication, and ServiceNow state mapping (`-5` Pending, `1` Open, `2` In Progress, `3` Resolved, `4` Closed Incomplete, `7` Closed Skipped).

---

## 4. Testing & Deployment

### Running Tests

```bash
pipenv run pytest -v backend/tests/test_ai_servicenow_module.py
```

### Render Deployment Compatibility

- Set `SERVICENOW_MODE=mock` for public Render demos (live mode is controlled strictly by backend env vars).
- Leave `ENABLE_LOCAL_TRANSFORMER` unset/`false` on Render free/starter tiers to keep RAM usage minimal.
- `Pipfile` manages all dependencies; run `pipenv requirements > requirements.txt` if Render requires `requirements.txt`.

### Known Limitations

- Synthetic dataset and knowledge base represent simulated university workflows for competition demonstration.
- Mock mode stores tasks in-memory per process; the Backend developer handles persistent PostgreSQL storage.
- Live ServiceNow mode targets scoped table `x_2345835_sentio_support_task` with Business Rule `"Sentio Enforce Unique Correlation ID"` and Flow Designer `"Sentio Department Routing"`. Note: if ServiceNow lacks a database-level unique index on `u_correlation_id`, extreme sub-millisecond concurrent POSTs rely on PostgreSQL `support_actions.alert_id` uniqueness plus Business Rule recovery.
