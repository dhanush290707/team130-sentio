"""ServiceNow REST API integration module with Mock and Live modes for Sentio.

Supports:
- Connection verification
- Coordinator-approved support task creation
- Department assignment
- Task status retrieval & synchronization
- Follow-up tracking
- Duplicate task prevention
"""

from __future__ import annotations

import hashlib
import os
import uuid
from datetime import datetime, timezone
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

DEFAULT_TABLE_NAME = "u_sentio_support_task"

# In-memory store for Mock mode & local duplicate-prevention index
_MOCK_TASKS: dict[str, dict[str, Any]] = {}
_DEDUP_INDEX: dict[str, str] = {}
_MOCK_COUNTER: int = 0

_MOCK_STATUS_PROGRESSION = {
    "New": "In Progress",
    "In Progress": "Assigned to Department",
    "Assigned to Department": "Follow-Up Scheduled",
    "Follow-Up Scheduled": "Resolved",
    "Resolved": "Resolved",
}


def get_servicenow_mode() -> str:
    """Return 'live' only when explicitly configured in trusted backend env."""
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


def _build_dedup_key(approved_action: dict[str, Any]) -> str:
    if approved_action.get("alert_id"):
        raw = f"{approved_action.get('student_id', '')}::{approved_action['alert_id']}"
    else:
        raw = (
            f"{approved_action.get('student_id', '')}::"
            f"{approved_action.get('suggested_department', '')}::"
            f"{approved_action.get('recommended_support_action', '')}"
        )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def reset_mock_store() -> None:
    """Clear in-memory mock tasks and deduplication index (useful for tests)."""
    global _MOCK_COUNTER
    _MOCK_TASKS.clear()
    _DEDUP_INDEX.clear()
    _MOCK_COUNTER = 0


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


def create_support_task(approved_action: dict[str, Any]) -> dict[str, Any]:
    """Create a ServiceNow support task ONLY after explicit coordinator approval.

    Args:
        approved_action: Dictionary containing student_id, suggested_department,
            recommended_support_action, coordinator_id, and approved_by_coordinator=True.

    Returns:
        Standardized task dictionary identical in structure across mock and live modes.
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

    dedup_key = _build_dedup_key(approved_action)
    mode = get_servicenow_mode()

    if dedup_key in _DEDUP_INDEX:
        existing_id = _DEDUP_INDEX[dedup_key]
        if mode == "mock" and existing_id in _MOCK_TASKS:
            existing = dict(_MOCK_TASKS[existing_id])
            existing["duplicate_prevented"] = True
            return existing
        existing = get_support_task_status(existing_id)
        existing["duplicate_prevented"] = True
        return existing

    now_iso = datetime.now(timezone.utc).isoformat()
    priority = str(approved_action.get("operational_priority", "medium")).lower()
    coordinator_notes = str(approved_action.get("coordinator_notes", "")).strip()

    if mode == "mock":
        global _MOCK_COUNTER
        _MOCK_COUNTER += 1
        task_id = f"SN-MOCK-{_MOCK_COUNTER:04d}"
        sys_id = uuid.uuid4().hex
        task_record = {
            "task_id": task_id,
            "sys_id": sys_id,
            "student_id": student_id,
            "assigned_department": department,
            "short_description": action_summary[:160],
            "operational_priority": priority,
            "status": "New",
            "follow_up_notes": coordinator_notes or "Awaiting departmental intake.",
            "approved_by_coordinator": True,
            "created_at": now_iso,
            "updated_at": now_iso,
            "duplicate_prevented": False,
            "mode": "mock",
            "simulated": True,
        }
        _MOCK_TASKS[task_id] = task_record
        _DEDUP_INDEX[dedup_key] = task_id
        return dict(task_record)

    instance_url, auth, table = _get_live_config()
    payload = {
        "u_student_id": student_id,
        "u_assigned_department": department,
        "short_description": action_summary[:160],
        "description": approved_action.get("reason_for_recommendation", action_summary),
        "u_operational_priority": priority,
        "u_coordinator_approved": "true",
        "u_follow_up_notes": coordinator_notes,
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
    resp.raise_for_status()
    result = resp.json().get("result", {})

    task_id = str(result.get("number") or result.get("sys_id"))
    _DEDUP_INDEX[dedup_key] = task_id
    return {
        "task_id": task_id,
        "sys_id": str(result.get("sys_id", "")),
        "student_id": student_id,
        "assigned_department": result.get("u_assigned_department", department),
        "short_description": result.get("short_description", action_summary[:160]),
        "operational_priority": priority,
        "status": str(result.get("state", "New")),
        "follow_up_notes": str(result.get("u_follow_up_notes", coordinator_notes)),
        "approved_by_coordinator": True,
        "created_at": str(result.get("sys_created_on", now_iso)),
        "updated_at": str(result.get("sys_updated_on", now_iso)),
        "duplicate_prevented": False,
        "mode": "live",
        "simulated": False,
    }


def get_support_task_status(task_id: str) -> dict[str, Any]:
    """Retrieve current status of a support task."""
    if not task_id or not isinstance(task_id, str):
        raise ValueError("task_id must be a non-empty string.")

    mode = get_servicenow_mode()
    if mode == "mock":
        if task_id not in _MOCK_TASKS:
            raise KeyError(f"Mock ServiceNow task '{task_id}' not found.")
        return dict(_MOCK_TASKS[task_id])

    instance_url, auth, table = _get_live_config()
    url = f"{instance_url}/api/now/table/{table}?sysparm_query=number={task_id}^ORsys_id={task_id}&sysparm_limit=1"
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

    item = results[0]
    return {
        "task_id": str(item.get("number") or task_id),
        "sys_id": str(item.get("sys_id", "")),
        "student_id": str(item.get("u_student_id", "")),
        "assigned_department": str(item.get("u_assigned_department", "")),
        "short_description": str(item.get("short_description", "")),
        "operational_priority": str(item.get("u_operational_priority", "medium")),
        "status": str(item.get("state", "Unknown")),
        "follow_up_notes": str(item.get("u_follow_up_notes", "")),
        "approved_by_coordinator": True,
        "created_at": str(item.get("sys_created_on", "")),
        "updated_at": str(item.get("sys_updated_on", "")),
        "duplicate_prevented": False,
        "mode": "live",
        "simulated": False,
    }


def sync_support_task(
    task_id: str,
    follow_up_notes: str | None = None,
) -> dict[str, Any]:
    """Synchronize task status and optionally record follow-up notes."""
    mode = get_servicenow_mode()
    now_iso = datetime.now(timezone.utc).isoformat()

    if mode == "mock":
        if task_id not in _MOCK_TASKS:
            raise KeyError(f"Mock ServiceNow task '{task_id}' not found.")
        task = _MOCK_TASKS[task_id]
        current_status = task["status"]
        task["status"] = _MOCK_STATUS_PROGRESSION.get(current_status, current_status)
        if follow_up_notes:
            task["follow_up_notes"] = follow_up_notes.strip()
        task["updated_at"] = now_iso
        return dict(task)

    current = get_support_task_status(task_id)
    if follow_up_notes:
        instance_url, auth, table = _get_live_config()
        sys_id = current["sys_id"]
        url = f"{instance_url}/api/now/table/{table}/{sys_id}"
        resp = requests.patch(
            url,
            auth=auth,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            json={"u_follow_up_notes": follow_up_notes.strip()},
            timeout=10.0,
        )
        resp.raise_for_status()
        current["follow_up_notes"] = follow_up_notes.strip()
        current["updated_at"] = now_iso
    return current
