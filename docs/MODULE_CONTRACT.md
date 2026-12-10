# Sentio — Module Contract (Placeholder)

> **Status:** Draft / Pending Team Agreement  
> **Participants:** Developer 2 (Backend) & Developer 3 (AI/ML & ServiceNow)

This document is a placeholder for the internal Python function interfaces invoked by `backend/services/` into `backend/ml/`, `backend/nlp/`, `backend/rag/`, and `backend/integrations/`.

The backend invokes all AI/ML and ServiceNow modules via **direct Python function calls** (no separate microservices).

**Do not finalize or implement interfaces until both developers review and agree on the function signatures and return types below.**

---

## Module Interface Groups (To Be Defined)

1. **`backend/ml/`** — Anomaly detection & risk scoring functions (Isolation Forest / Scikit-learn)
2. **`backend/nlp/`** — Text signal & sentiment/risk extraction functions (Hugging Face Transformers)
3. **`backend/rag/`** — Knowledge base retrieval functions (FAISS)
4. **`backend/integrations/nvidia/`** — Nemotron LLM summarization/reasoning client
5. **`backend/integrations/servicenow/`** — ServiceNow REST API & Flow Designer trigger functions (supporting `SERVICENOW_MODE=mock` and live mode)

---

## Contract Template

For each agreed function, document:

1. **Module & Function Signature** (with Python type hints)
2. **Input Parameters**
3. **Return Type / Dictionary / Pydantic Model**
4. **Error Handling & Mock Behavior**
