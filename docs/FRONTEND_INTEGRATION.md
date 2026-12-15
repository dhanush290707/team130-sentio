# Sentio — Frontend Integration Guide

Everything the Frontend developer needs to connect the React + Vite app (`frontend/src/services/`) to the FastAPI backend.

---

## 1. Base URL & CORS

- **Local Backend:** `http://localhost:8000`
- **Swagger UI:** `http://localhost:8000/docs`
- **CORS:** Configured via `CORS_ORIGINS` (defaults to `http://localhost:5173` and `http://127.0.0.1:5173`). Add your Render frontend URL to `CORS_ORIGINS` in production.

---

## 2. Try Demo vs Coordinator Workspace

1. On entering **Try Demo**, call `POST /api/demo/session` once and store `session_token` in `localStorage` or React state.
2. Attach `headers: { "X-Demo-Session": sessionToken }` to every API call (`GET /api/dashboard`, `GET /api/alerts`, `POST /api/alerts/:id/approve`, `POST /api/demo/run`, `POST /api/demo/reset`, etc.).
3. If any call returns `401 Unauthorized` (expired session), call `POST /api/demo/session` to refresh.
4. For the default **Coordinator Workspace**, omit `X-Demo-Session`.

---

## 3. Recommended UI Flows

- **Dashboard:** `GET /api/dashboard` (KPIs, Recharts `priority_distribution`, `department_distribution`, `support_trends`, `recent_activity`).
- **Early Warning Queue:** `GET /api/alerts?status=pending_coordinator_review` → click row → `GET /api/alerts/{alert_id}` to display:
  - `student_reported_facts`
  - `triggered_rules` (rule-based observations)
  - `ml_demonstration_results` (clearly labeled as operational demo only, with disclaimer)
  - `recommendation` (`supporting_resource_references`, `relevant_limitations`, `llm_mode`)
- **Human-in-the-Loop Actions:**
  - Edit: `PATCH /api/alerts/{alert_id}/recommendation`
  - Approve & Trigger ServiceNow: `POST /api/alerts/{alert_id}/approve`
  - Dismiss: `POST /api/alerts/{alert_id}/dismiss`
- **ServiceNow Tracking:** `GET /api/support-actions`, `POST /api/support-actions/{action_id}/sync`, and `POST /api/support-actions/{action_id}/retry` (if `status === "Failed"`).
- **Impact Page:** `GET /api/impact` (display `disclaimer` and `simulated: true` badge alongside `comparisons`).


---

## 4. Authentication & CSRF Setup in React

1. Configure `fetch` (`credentials: "include"`) or Axios (`withCredentials: true`) on all API calls so the browser sends the HTTP-only `sentio_session` cookie.
2. Call `GET /api/auth/me` on app startup; if `401`, redirect to the Coordinator Login screen and call `POST /api/auth/login`.
3. Store `user.csrf_token` from `/api/auth/login` or `/api/auth/me` in React memory (or read the `sentio_csrf` cookie if same-site) and attach `"X-CSRF-Token": csrfToken` on every `POST`, `PATCH`, `PUT`, and `DELETE` request (including `POST /api/auth/logout`).
