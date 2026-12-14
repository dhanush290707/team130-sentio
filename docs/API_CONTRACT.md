# Sentio — REST API Contract

> **Status:** Finalized (Implemented in FastAPI)  
> **Base URL (Local):** `http://localhost:8000`  
> **Interactive Docs:** `/docs` (Swagger UI), `/redoc` (ReDoc)

---

## 1. Session Management & Conventions

- **Format:** JSON (`snake_case` fields, UTC ISO-8601 timestamps).
- **Demo Isolation (`X-Demo-Session` header):**
  - Call `POST /api/demo/session` to obtain a `session_token`.
  - Pass `X-Demo-Session: <session_token>` on any endpoint (`/api/dashboard`, `/api/students`, `/api/alerts`, `/api/support-actions`, `/api/impact`, `/api/demo/run`, `/api/demo/reset`) to isolate data to that visitor's session.
  - Omit `X-Demo-Session` to use the default Coordinator Workspace.
- **Status Conventions:**
  - `human_review_status`: `"pending_coordinator_review"` | `"approved"` | `"dismissed"`
  - `operational_priority`: `"high"` | `"medium"` | `"low"` | `"none"`
  - `support_action.status`: `"Pending"` | `"Open"` | `"In Progress"` | `"Resolved"` | `"Closed Incomplete"` | `"Closed Skipped"` | `"Failed"` *(ServiceNow states `-5, 1, 2, 3, 4, 7`; only `"Resolved"` counts as completed)*
- **Error Responses:** Standard FastAPI JSON `{"detail": "<message>"}` with `400`, `401` (invalid/expired demo token), `404`, `409` (invalid state transition), `422` (validation), `429` (rate limit), `502` (upstream ServiceNow error).

---

## 2. Endpoints

### Health
- **`GET /api/health`** → `200 OK`
  ```json
  {
    "status": "healthy",
    "app_name": "Sentio — Early Warning System API",
    "version": "0.1.0",
    "environment": "development",
    "database_status": "ok",
    "database_backend": "postgresql",
    "servicenow_mode": "mock",
    "timestamp": "2026-12-12T13:55:00Z"
  }
  ```

### Dashboard & Impact
- **`GET /api/dashboard`** → `200 OK` (`total_students`, `total_alerts`, `pending_reviews`, `approved_alerts`, `dismissed_alerts`, `unresolved_support_requests`, `active_support_actions`, `completed_support_actions`, `priority_distribution`, `department_distribution`, `support_trends`, `recent_activity`)
- **`GET /api/impact`** → `200 OK` (`simulated: true`, `disclaimer`, `avg_unresolved_request_duration_days`, `estimated_time_to_identify_hours`, `estimated_time_to_initiate_assistance_hours`, `total_alerts_processed`, `coordinator_approved_actions`, `comparisons`)

### Students
- **`GET /api/students?department=&search=&limit=50&offset=0`** → `200 OK` (`{"items": [...], "total": int}`)
- **`GET /api/students/{student_id}`** → `200 OK` (includes `engagement_history`, `observations`, `support_requests`)

### Early Warnings
- **`GET /api/alerts?status=&priority=&department=&search=&sort_by=created_at&sort_order=desc&limit=50&offset=0`** → `200 OK`
  - Supports semantic `sort_by=operational_priority` (`high` > `medium` > `low` > `none`, with oldest `created_at` first as secondary ordering when sorting by priority).
  - `AlertSummary` includes `signal_source` (`"support_request"` | `"engagement_observation"` | `"mixed"` | `"unclassified"`) derived strictly from `triggered_rules` rule identifiers.
- **`GET /api/alerts/{alert_id}`** → `200 OK` (full explainable evidence; restricted engagement fields omitted when student `consent_engagement_tracking` is false)
- **`GET /api/alerts/{alert_id}/activity?limit=25&offset=0`** → `200 OK` (`{"items": [ActivityItem], "total": int}` scoped to the alert and its ServiceNow support action)
- **`PATCH /api/alerts/{alert_id}/recommendation`**
  - Body: `{"recommended_support_action": "...", "suggested_department": "...", "reason_for_recommendation": "...", "operational_priority": "high|medium|low|none", "priority_change_reason": "..."}` (requires `pending_coordinator_review`; `priority_change_reason` required when changing `operational_priority`)
  - Response: `200 OK` (`RecommendationOut` with `modified_by_coordinator`, preserved `llm_mode` provenance, and updated `operational_priority`)
- **`POST /api/alerts/{alert_id}/approve`**
  - Body (optional): `{"coordinator_notes": "..."}`
  - Response: `200 OK` (`{"alert": AlertDetail, "support_action": SupportActionOut}`)
- **`POST /api/alerts/{alert_id}/dismiss`**
  - Body: `{"coordinator_notes": "..."}` (required, min 3 chars)
  - Response: `200 OK` (`AlertDetail`)

### Support Actions (ServiceNow)
- **`GET /api/support-actions?status=&queue=&priority=&department=&search=&limit=50&offset=0`** → `200 OK` (`{"items": [...], "total": int}`; `queue` accepts `"active"` or `"closed"`, and `total` reflects all matching records across pages)
- **`GET /api/support-actions/{action_id}`** → `200 OK` (`SupportActionOut`)
- **`POST /api/support-actions/{action_id}/sync`**
  - Body (optional): `{"follow_up_notes": "..."}`
  - Response: `200 OK` (`SupportActionOut`)
- **`POST /api/support-actions/{action_id}/retry`**
  - Retries ServiceNow task creation if `approve` succeeded in DB but ServiceNow returned an error.
  - Response: `200 OK` (`SupportActionOut`)

### Try Demo
- **`POST /api/demo/session`** → `200 OK` (`{"session_token": "...", "expires_at": "...", "servicenow_mode": "mock", "seeded_students": 12, "seeded_alerts": ...}`)
- **`GET /api/demo/scenarios`** → `200 OK` (list of 7 predefined scenarios including `sustained_engagement_decline` and `temporary_fluctuation`)
- **`POST /api/demo/run`** *(Requires `X-Demo-Session`)*
  - Body: `{"scenario_id": "repeated_requests"}`
  - Response: `200 OK` (`DemoRunResponse`)
- **`POST /api/demo/reset`** *(Requires `X-Demo-Session`)*
  - Response: `200 OK` (`DemoResetResponse`)


---

## 3. Coordinator Authentication, Cookies & CSRF (Render Topology)

All operational endpoints (`/api/dashboard`, `/api/students`, `/api/alerts`, `/api/support-actions`, `/api/impact`) require an authenticated coordinator or reviewer session via HTTP-only cookie (`sentio_session`), and state-changing requests require the `X-CSRF-Token` header.

- **Public Endpoints:** `GET /api/health`, `POST /api/auth/login`
- **Auth Endpoints:**
  - `POST /api/auth/login` — Body: `{"username": "...", "password": "..."}`. Sets HTTP-only `sentio_session` cookie + `sentio_csrf` cookie and returns `user` (with `csrf_token`). Rate-limited (`429` after 5 failed attempts in 5 minutes).
  - `POST /api/auth/logout` — Requires `sentio_session` cookie + `X-CSRF-Token` header. Revokes session in DB and clears cookies.
  - `GET /api/auth/me` — Returns current `CoordinatorUserOut` (`id`, `username`, `display_name`, `role`, `csrf_token`, `expires_at`).
- **Demo Endpoints (`/api/demo/*`):** Disabled (`403 Forbidden`) when `ENVIRONMENT=production` unless `ENABLE_DEMO_ENDPOINTS=true`.
- **Render Deployment Cookie & CORS Configuration:**
  - If React frontend and FastAPI backend are hosted on different Render subdomains (e.g., `sentio-ui.onrender.com` and `sentio-api.onrender.com`), configure:
    - `ENVIRONMENT=production`
    - `CORS_ORIGINS=https://sentio-ui.onrender.com` (never `*` when credentials are enabled)
    - `COOKIE_SECURE=true`
    - `COOKIE_SAMESITE=none` *(required for cross-origin HTTPS cookies; use `lax` if hosted under the same domain)*
    - `ENABLE_DEMO_ENDPOINTS=false`
