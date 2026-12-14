"""ServiceNow REST API integration module with Mock and Live modes for Sentio.

Configured for the Sentio ServiceNow scoped application:
- Scope: x_2345835_sentio
- Table: x_2345835_sentio_support_task
- Workflow: Sentio Department Routing (Flow Designer)
- Duplicate Prevention: u_correlation_id + Business Rule ("Sentio Enforce Unique Correlation ID")
"""

from __future__ import annotations

import hashlib
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

DEFAULT_TABLE_NAME = "x_2345835_sentio_support_task"

# ServiceNow state code -> (normalized backend status, ServiceNow state label)
SERVICENOW_STATE_MAP: dict[str, tuple[str, str]] = {
    "-5": ("Pending", "Pending"),
    "1": ("Open", "Open"),
    "2": ("In Progress", "Work in Progress"),
    "3": ("Resolved", "Closed Complete"),
    "4": ("Closed Incomplete", "Closed Incomplete"),
    "7": ("Closed Skipped", "Closed Skipped"),
}

_LABEL_TO_CODE: dict[str, str] = {
    label.lower(): code for code, (_, label) in SERVICENOW_STATE_MAP.items()
}
_LABEL_TO_CODE["new"] = "1"
_LABEL_TO_CODE["in progress"] = "2"

# In-memory store for Mock mode & local cache
_MOCK_TASKS: dict[str, dict[str, Any]] = {}
_DEDUP_INDEX: dict[str, str] = {}
_MOCK_COUNTER: int = 0

_MOCK_STATE_PROGRESSION = {
    "1": "2",   # Open -> Work in Progress
    "2": "3",   # Work in Progress -> Closed Complete
    "3": "3",   # Terminal
    "-5": "2",  # Pending -> Work in Progress
}


def map_servicenow_state(raw_state: Any) -> tuple[str, str, str]:
    """Map a ServiceNow state code or label to (normalized_status, raw_state, state_label).

    Does NOT classify Closed Incomplete (4) or Closed Skipped (7) as Resolved.
    Handles unknown state values gracefully.
    """
    if raw_state is None:
        return "Unknown", "", "Unknown"
    raw_str = str(raw_state).strip()
    if raw_str in SERVICENOW_STATE_MAP:
        norm_status, label = SERVICENOW_STATE_MAP[raw_str]
        return norm_status, raw_str, label
    mapped_code = _LABEL_TO_CODE.get(raw_str.lower())
    if mapped_code is not None:
        norm_status, label = SERVICENOW_STATE_MAP[mapped_code]
        return norm_status, mapped_code, label
    return f"Unknown ({raw_str})", raw_str, f"Unknown ({raw_str})"


def _extract_ref_value(field_val: Any) -> str | None:
    """Extract display/value string from ServiceNow reference fields or plain strings."""
    if field_val is None or field_val == "":
        return None
    if isinstance(field_val, dict):
        return str(field_val.get("display_value") or field_val.get("value") or "") or None
    return str(field_val)


def get_servicenow_mode(mode_override: str | None = None) -> str:
    """Return 'live' only when explicitly configured in trusted backend env."""
    if mode_override is not None:
        return "live" if str(mode_override).strip().lower() == "live" else "mock"
    mode = os.getenv("SERVICENOW_MODE", "mock").strip().lower()
    return "live" if mode == "live" else "mock"


def _get_live_config() -> tuple[str, tuple[str, str], str]:
    instance_url = os.getenv("SERVICENOW_INSTANCE_URL", "").strip().rstrip("/")
    username = os.getenv("SERVICENOW_USERNAME", "").strip()
    password = os.getenv("SERVICENOW_PASSWORD", "").strip()
    table = os.getenv("SERVICENOW_TABLE", DEFAULT_TABLE_NAME).strip() or DEFAULT_TABLE_NAME
    if not instance_url or not username or not password:
        raise RuntimeError(
            "Live ServiceNow mode requires SERVICENOW_INSTANCE_URL, "
            "SERVICENOW_USERNAME, and SERVICENOW_PASSWORD."
        )
    return instance_url, (username, password), table


def build_correlation_id(approved_action: dict[str, Any]) -> str:
    """Generate a stable <=32-char SHA-256 correlation ID for u_correlation_id (max 64)."""
    if approved_action.get("correlation_id"):
        return str(approved_action["correlation_id"]).strip()[:64]
    if approved_action.get("alert_id"):
        raw = f"{approved_action.get('student_id', '')}::{approved_action['alert_id']}"
    else:
        raw = (
            f"{approved_action.get('student_id', '')}::"
            f"{approved_action.get('suggested_department', '')}::"
            f"{approved_action.get('recommended_support_action', '')}"
        )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def reset_mock_store() -> None:
    """Clear in-memory mock tasks and deduplication index (useful for tests)."""
    global _MOCK_COUNTER
    _MOCK_TASKS.clear()
    _DEDUP_INDEX.clear()
    _MOCK_COUNTER = 0


def _format_live_record(
    item: dict[str, Any],
    fallback_student_id: str = "",
    fallback_department: str = "",
    fallback_desc: str = "",
    fallback_priority: str = "medium",
    fallback_notes: str = "",
    fallback_corr_id: str = "",
    duplicate_prevented: bool = False,
) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    norm_status, raw_state, state_label = map_servicenow_state(item.get("state", "1"))
    return {
        "task_id": str(item.get("number") or item.get("sys_id") or ""),
        "sys_id": str(item.get("sys_id", "")),
        "correlation_id": str(item.get("u_correlation_id") or fallback_corr_id),
        "student_id": str(item.get("u_student_id") or fallback_student_id),
        "assigned_department": str(item.get("u_assigned_department") or fallback_department),
        "assignment_group": _extract_ref_value(item.get("assignment_group")),
        "short_description": str(item.get("short_description") or fallback_desc),
        "operational_priority": str(item.get("u_operational_priority") or fallback_priority),
        "status": norm_status,
        "raw_state": raw_state,
        "state_label": state_label,
        "follow_up_notes": str(item.get("u_follow_up_notes") or fallback_notes),
        "approved_by_coordinator": True,
        "created_at": str(item.get("sys_created_on") or now_iso),
        "updated_at": str(item.get("sys_updated_on") or now_iso),
        "duplicate_prevented": duplicate_prevented,
        "mode": "live",
        "simulated": False,
    }


def _find_live_task_by_correlation_id(
    instance_url: str,
    auth: tuple[str, str],
    table: str,
    correlation_id: str,
) -> dict[str, Any] | None:
    """Query ServiceNow for an existing task matching u_correlation_id."""
    url = (
        f"{instance_url}/api/now/table/{table}"
        f"?sysparm_query=u_correlation_id={correlation_id}&sysparm_limit=1"
    )
    resp = requests.get(
        url,
        auth=auth,
        headers={"Accept": "application/json"},
        timeout=10.0,
    )
    resp.raise_for_status()
    results = resp.json().get("result", [])
    return results[0] if results else None


def check_servicenow_connection() -> dict[str, Any]:
    """Verify ServiceNow connectivity (simulated in mock mode, REST check in live mode)."""
    mode = get_servicenow_mode()
    if mode == "mock":
        return {
            "connected": True,
            "mode": "mock",
            "simulated": True,
            "instance_url": "mock://servicenow-demo",
            "table": DEFAULT_TABLE_NAME,
            "message": "Mock ServiceNow mode active; no external API calls made.",
        }

    try:
        instance_url, auth, table = _get_live_config()
        url = f"{instance_url}/api/now/table/{table}?sysparm_limit=1"
        resp = requests.get(
            url,
            auth=auth,
            headers={"Accept": "application/json"},
            timeout=10.0,
        )
        resp.raise_for_status()
        return {
            "connected": True,
            "mode": "live",
            "simulated": False,
            "instance_url": instance_url,
            "table": table,
            "message": "Connected to ServiceNow instance successfully.",
        }
    except Exception as exc:
        return {
            "connected": False,
            "mode": "live",
            "simulated": False,
            "instance_url": os.getenv("SERVICENOW_INSTANCE_URL", ""),
            "table": os.getenv("SERVICENOW_TABLE", DEFAULT_TABLE_NAME),
            "message": f"ServiceNow connection check failed: {type(exc).__name__}",
        }


def verify_servicenow_permissions_readonly() -> dict[str, Any]:
    """Safely inspect effective read-only permissions for the integration user."""
    instance_url, auth, table = _get_live_config()
    headers = {"Accept": "application/json"}

    sentio_resp = requests.get(
        f"{instance_url}/api/now/table/{table}?sysparm_limit=1",
        auth=auth,
        headers=headers,
        timeout=10.0,
    )
    user_resp = requests.get(
        f"{instance_url}/api/now/table/sys_user?sysparm_limit=1",
        auth=auth,
        headers=headers,
        timeout=10.0,
    )
    incident_resp = requests.get(
        f"{instance_url}/api/now/table/incident?sysparm_limit=1",
        auth=auth,
        headers=headers,
        timeout=10.0,
    )

    return {
        "table": table,
        "sentio_table_read_status": sentio_resp.status_code,
        "sentio_table_accessible": sentio_resp.status_code == 200,
        "sys_user_restricted": user_resp.status_code in {401, 403},
        "sys_user_status": user_resp.status_code,
        "incident_restricted": incident_resp.status_code in {401, 403},
        "incident_status": incident_resp.status_code,
    }


def create_support_task(
    approved_action: dict[str, Any],
    *,
    mode_override: str | None = None,
) -> dict[str, Any]:
    """Create a ServiceNow support task ONLY after explicit coordinator approval.

    Uses persistent u_correlation_id lookup & recovery in live mode so retries
    and backend restarts never create duplicate tasks.
    """
    if not isinstance(approved_action, dict):
        raise ValueError("approved_action must be a dictionary.")

    if not approved_action.get("approved_by_coordinator", False):
        raise ValueError(
            "Explicit coordinator approval (approved_by_coordinator=True) is mandatory "
            "before creating a ServiceNow support task."
        )

    student_id = str(approved_action.get("student_id", "")).strip()
    department = str(approved_action.get("suggested_department", "Student Wellbeing")).strip()
    action_summary = str(approved_action.get("recommended_support_action", "")).strip()
    if not student_id or not action_summary:
        raise ValueError("approved_action must include student_id and recommended_support_action.")

    correlation_id = build_correlation_id(approved_action)
    mode = get_servicenow_mode(mode_override)

    if correlation_id in _DEDUP_INDEX:
        existing_id = _DEDUP_INDEX[correlation_id]
        if mode == "mock" and existing_id in _MOCK_TASKS:
            existing = dict(_MOCK_TASKS[existing_id])
            existing["duplicate_prevented"] = True
            return existing
        if mode == "live":
            existing = get_support_task_status(existing_id, mode_override=mode_override)
            existing["duplicate_prevented"] = True
            return existing

    now_iso = datetime.now(timezone.utc).isoformat()
    priority = str(approved_action.get("operational_priority", "medium")).lower()
    if priority not in {"high", "medium", "low", "none"}:
        priority = "medium"
    coordinator_notes = str(approved_action.get("coordinator_notes", "")).strip()

    if mode == "mock":
        global _MOCK_COUNTER
        _MOCK_COUNTER += 1
        task_id = f"SN-MOCK-{_MOCK_COUNTER:04d}"
        sys_id = uuid.uuid4().hex
        norm_status, raw_state, state_label = map_servicenow_state("1")
        task_record = {
            "task_id": task_id,
            "sys_id": sys_id,
            "correlation_id": correlation_id,
            "student_id": student_id,
            "assigned_department": department,
            "assignment_group": department,
            "short_description": action_summary[:160],
            "operational_priority": priority,
            "status": norm_status,
            "raw_state": raw_state,
            "state_label": state_label,
            "follow_up_notes": coordinator_notes or "Awaiting departmental intake.",
            "approved_by_coordinator": True,
            "created_at": now_iso,
            "updated_at": now_iso,
            "duplicate_prevented": False,
            "mode": "mock",
            "simulated": True,
        }
        _MOCK_TASKS[task_id] = task_record
        _DEDUP_INDEX[correlation_id] = task_id
        return dict(task_record)

    instance_url, auth, table = _get_live_config()

    # Persistent pre-check in ServiceNow by u_correlation_id (survives restarts)
    existing_live = _find_live_task_by_correlation_id(instance_url, auth, table, correlation_id)
    if existing_live is not None:
        formatted = _format_live_record(
            existing_live,
            fallback_student_id=student_id,
            fallback_department=department,
            fallback_desc=action_summary[:160],
            fallback_priority=priority,
            fallback_notes=coordinator_notes,
            fallback_corr_id=correlation_id,
            duplicate_prevented=True,
        )
        _DEDUP_INDEX[correlation_id] = formatted["task_id"]
        return formatted

    payload = {
        "u_student_id": student_id[:40],
        "u_assigned_department": department,
        "short_description": action_summary[:160],
        "description": approved_action.get("reason_for_recommendation", action_summary),
        "u_operational_priority": priority,
        "u_coordinator_approved": True,
        "u_follow_up_notes": coordinator_notes[:1000],
        "u_correlation_id": correlation_id,
        "state": "1",
    }
    url = f"{instance_url}/api/now/table/{table}"
    resp = requests.post(
        url,
        auth=auth,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        json=payload,
        timeout=10.0,
    )

    # Recover if Business Rule ("Sentio Enforce Unique Correlation ID") rejected a concurrent duplicate
    if resp.status_code in {400, 403, 409}:
        recovered = _find_live_task_by_correlation_id(instance_url, auth, table, correlation_id)
        if recovered is not None:
            formatted = _format_live_record(
                recovered,
                fallback_student_id=student_id,
                fallback_department=department,
                fallback_desc=action_summary[:160],
                fallback_priority=priority,
                fallback_notes=coordinator_notes,
                fallback_corr_id=correlation_id,
                duplicate_prevented=True,
            )
            _DEDUP_INDEX[correlation_id] = formatted["task_id"]
            return formatted

    resp.raise_for_status()
    result = resp.json().get("result", {})
    formatted = _format_live_record(
        result,
        fallback_student_id=student_id,
        fallback_department=department,
        fallback_desc=action_summary[:160],
        fallback_priority=priority,
        fallback_notes=coordinator_notes,
        fallback_corr_id=correlation_id,
        duplicate_prevented=False,
    )
    _DEDUP_INDEX[correlation_id] = formatted["task_id"]
    return formatted


def get_support_task_status(
    task_id: str,
    *,
    mode_override: str | None = None,
) -> dict[str, Any]:
    """Retrieve current status of a support task."""
    if not task_id or not isinstance(task_id, str):
        raise ValueError("task_id must be a non-empty string.")

    mode = get_servicenow_mode(mode_override)
    if mode == "mock":
        if task_id not in _MOCK_TASKS:
            raise KeyError(f"Mock ServiceNow task '{task_id}' not found.")
        return dict(_MOCK_TASKS[task_id])

    instance_url, auth, table = _get_live_config()
    url = (
        f"{instance_url}/api/now/table/{table}"
        f"?sysparm_query=number={task_id}^ORsys_id={task_id}&sysparm_limit=1"
    )
    resp = requests.get(
        url,
        auth=auth,
        headers={"Accept": "application/json"},
        timeout=10.0,
    )
    resp.raise_for_status()
    results = resp.json().get("result", [])
    if not results:
        raise KeyError(f"ServiceNow task '{task_id}' not found.")
    return _format_live_record(results[0])


def sync_support_task(
    task_id: str,
    follow_up_notes: str | None = None,
    wait_for_workflow_seconds: float = 0.0,
    *,
    mode_override: str | None = None,
) -> dict[str, Any]:
    """Synchronize task status (accounting for async Flow Designer execution) and update notes."""
    mode = get_servicenow_mode(mode_override)
    now_iso = datetime.now(timezone.utc).isoformat()

    if mode == "mock":
        if task_id not in _MOCK_TASKS:
            raise KeyError(f"Mock ServiceNow task '{task_id}' not found.")
        task = _MOCK_TASKS[task_id]
        next_code = _MOCK_STATE_PROGRESSION.get(task["raw_state"], task["raw_state"])
        norm_status, raw_state, state_label = map_servicenow_state(next_code)
        task["status"] = norm_status
        task["raw_state"] = raw_state
        task["state_label"] = state_label
        if follow_up_notes:
            task["follow_up_notes"] = follow_up_notes.strip()[:1000]
        task["updated_at"] = now_iso
        return dict(task)

    # Bounded wait if caller explicitly requests waiting for async Flow Designer transition
    bounded_wait = min(max(0.0, float(wait_for_workflow_seconds)), 5.0)
    if bounded_wait > 0.0:
        time.sleep(bounded_wait)

    current = get_support_task_status(task_id, mode_override=mode_override)
    if follow_up_notes:
        instance_url, auth, table = _get_live_config()
        sys_id = current["sys_id"]
        url = f"{instance_url}/api/now/table/{table}/{sys_id}"
        resp = requests.patch(
            url,
            auth=auth,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            json={"u_follow_up_notes": follow_up_notes.strip()[:1000]},
            timeout=10.0,
        )
        resp.raise_for_status()
        current = get_support_task_status(task_id, mode_override=mode_override)
    return current
