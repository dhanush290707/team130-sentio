# Sentio — Module Contract

> **Status:** Proposed Implementation Contract (Ready for Backend Integration)  
> **Participants:** Developer 2 (Backend) & Developer 3 (AI/ML & ServiceNow)

The FastAPI backend (`backend/services/`) invokes all AI/ML, NLP, RAG, and ServiceNow modules via **direct Python function calls** (no separate microservices and no direct PostgreSQL access inside AI/ServiceNow modules).

---

## 1. Exact Backend Imports

```python
from backend.data import generate_synthetic_dataset, get_demo_scenario, list_demo_scenarios
from backend.ml import (
    detect_early_warnings,
    generate_explainable_alert,
    run_demo_scenario,
)
from backend.nlp import analyze_feedback
from backend.rag import generate_recommendation, retrieve_support_resources
from backend.integrations.servicenow import (
    check_servicenow_connection,
    create_support_task,
    get_support_task_status,
    sync_support_task,
)
```

---

## 2. Function Signatures & Contracts

### Data & Demo Scenarios (`backend/data/`)

1. **`generate_synthetic_dataset(num_students: int = 50, seed: int = 42, save_to_disk: bool = True) -> dict[str, Any]`**
   - **Returns:** `{"students": list[dict], "summary": dict, "metadata": dict}`
2. **`run_demo_scenario(scenario_id: str) -> dict[str, Any]`**
   - **Valid `scenario_id`s:** `"repeated_requests"`, `"unresolved_request"`, `"resource_access_difficulty"`, `"academic_difficulties"`, `"normal"`
   - **Returns:** `{"scenario_id", "scenario_title", "scenario_description", "input_observations", "triggered_rules", "ml_demonstration_results", "feedback_analysis", "explainable_alert", "alert_generated", "retrieved_resources", "recommended_support_action"}`
   - **Errors:** Raises `ValueError` for unknown `scenario_id`.

### Hybrid Early Warning & Explainable AI (`backend/ml/`)

3. **`detect_early_warnings(student_data: dict[str, Any], rule_config: RuleConfig | None = None) -> dict[str, Any]`**
   - **Returns:** `{"student_id": str, "early_warning_flagged": bool, "triggered_rules_count": int, "triggered_rules": list[dict], "ml_demonstration": dict}`
4. **`generate_explainable_alert(student_data: dict[str, Any]) -> dict[str, Any]`**
   - **Returns:** Structured alert dict with `alert_generated`, `alert_title`, `concise_summary`, `operational_priority` (`"high" | "medium" | "low" | "none"`), `human_review_status` (`"pending_coordinator_review"` or `"not_required"`), `triggered_rules`, `supporting_observations`, `relevant_activity_timeline`, `information_sources`, `student_reported_facts`, `rule_based_observations`, `ml_demonstration_results`, `ai_generated_recommendations`, `recommended_assistance`, and `recommendation_limitations`.

### NLP & RAG (`backend/nlp/`, `backend/rag/`)

5. **`analyze_feedback(text: str) -> dict[str, Any]`**
   - **Returns:** `{"cleaned_text": str, "contextual_sentiment": dict, "explicit_concerns": list[str], "requested_assistance": list[str], "has_explicit_concern_or_request": bool, "disclaimer": str}`
6. **`retrieve_support_resources(query: str, top_k: int = 3, min_score: float = 0.05) -> list[dict[str, Any]]`**
   - **Returns:** List of matching university knowledge-base resource dicts with `similarity_score`. Returns `[]` if no resource meets `min_score`.
7. **`generate_recommendation(observations: dict[str, Any], top_k: int = 3) -> dict[str, Any]`**
   - **Returns:** `{"recommended_support_action", "suggested_department", "reason_for_recommendation", "supporting_resource_references", "relevant_limitations", "llm_mode", "retrieved_resources", "retrieval_query"}`

### ServiceNow Workflow Integration (`backend/integrations/servicenow/`)

- **Target Table:** `x_2345835_sentio_support_task` (overridable via `SERVICENOW_TABLE`)
- **State Mapping:** `-5` → `Pending`, `1` → `Open`, `2` → `In Progress` (`Work in Progress`), `3` → `Resolved` (`Closed Complete`), `4` → `Closed Incomplete`, `7` → `Closed Skipped`.

8. **`check_servicenow_connection() -> dict[str, Any]`**
   - **Returns:** `{"connected": bool, "mode": "mock" | "live", "simulated": bool, "instance_url": str, "table": str, "message": str}`
9. **`create_support_task(approved_action: dict[str, Any]) -> dict[str, Any]`**
   - **Required keys in `approved_action`:** `student_id`, `recommended_support_action`, `suggested_department`, `approved_by_coordinator=True` (optional: `alert_id`, `correlation_id`, `operational_priority`, `coordinator_notes`).
   - **Guardrail:** Raises `ValueError` if `approved_by_coordinator` is not `True`.
   - **Persistent Deduplication:** Generates a 32-char SHA-256 `u_correlation_id`, queries ServiceNow by `u_correlation_id` before `POST`, includes `u_correlation_id` in `POST`, and recovers existing records if Business Rule `"Sentio Enforce Unique Correlation ID"` rejects a duplicate.
10. **`get_support_task_status(task_id: str) -> dict[str, Any]`**
    - **Errors:** Raises `KeyError` if `task_id` is not found; `ValueError` if invalid.
11. **`sync_support_task(task_id: str, follow_up_notes: str | None = None, wait_for_workflow_seconds: float = 0.0) -> dict[str, Any]`**
    - Supports bounded wait (`<= 5.0s`) for async Flow Designer execution (`Sentio Department Routing`), updates `u_follow_up_notes` via `PATCH`, and returns normalized `status`, `raw_state`, `state_label`, and `assignment_group`.
12. **`verify_servicenow_permissions_readonly() -> dict[str, Any]`**
    - Safely inspects `GET` access on `x_2345835_sentio_support_task` and verifies `sys_user` / `incident` are restricted (`401`/`403`).
