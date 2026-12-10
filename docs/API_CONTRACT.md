# Sentio — API Contract (Placeholder)

> **Status:** Draft / Pending Team Agreement  
> **Participants:** Developer 1 (Frontend) & Developer 2 (Backend)

This document is a placeholder for the REST API contract between the React frontend (`frontend/src/services/`) and the FastAPI backend (`backend/routes/`).

**Do not finalize or implement endpoints until both developers review and agree on the schemas below.**

---

## Proposed Endpoint Groups (To Be Defined)

- `GET /health` — Service health check
- Student / Cohort Risk Overview endpoints
- Student Detail & Early-Warning Signal endpoints
- AI / Coordinator Summary & RAG Recommendation endpoints
- ServiceNow Case / Outreach Trigger endpoints

---

## Contract Template

For each agreed endpoint, document:

1. **Method & Path** (e.g., `GET /api/...`)
2. **Request Parameters / Body** (JSON / Pydantic schema)
3. **Response Schema** (JSON structure & status codes)
4. **Error Responses**
