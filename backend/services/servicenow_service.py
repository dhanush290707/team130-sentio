"""ServiceNow workflow service bridging FastAPI, DB persistence, and backend.integrations.servicenow."""

from __future__ import annotations

import inspect
import os
import re
import threading
from typing import Any

import anyio
from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from backend.config import get_settings
from backend.integrations.servicenow import (
    create_support_task,
    get_support_task_status,
    sync_support_task,
)
from backend.models import EarlyWarningAlert, Student, SupportAction
from backend.schemas import SupportActionListResponse, SupportActionOut
from backend.services.serializers import record_activity, serialize_support_action


_SERVICENOW_MODE_LOCK = threading.RLock()


def _sanitize_error_msg(exc: Exception) -> str:
    msg = re.sub(r"https?://\S+", "[SERVICENOW_URL]", str(exc))
    return f"{type(exc).__name__}: {msg}"[:400]


def _invoke_servicenow_with_mode(
    demo_session_id: str | None,
    fn: Any,
    *args: Any,
    **kwargs: Any,
) -> Any:
    """Force mock mode for public demo sessions; allow live only via trusted backend config."""
    settings = get_settings()
    effective_mode = "mock" if demo_session_id is not None else settings.trusted_servicenow_mode
    try:
        accepts_override = "mode_override" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        accepts_override = False

    if accepts_override:
        return fn(*args, mode_override=effective_mode, **kwargs)

    with _SERVICENOW_MODE_LOCK:
        prev_mode = os.environ.get("SERVICENOW_MODE")
        os.environ["SERVICENOW_MODE"] = effective_mode
        try:
            return fn(*args, **kwargs)
        finally:
            if prev_mode is None:
                os.environ.pop("SERVICENOW_MODE", None)
            else:
                os.environ["SERVICENOW_MODE"] = prev_mode


async def create_or_retry_support_action(
    db: Session,
    alert: EarlyWarningAlert,
    demo_session_id: str | None = None,
    coordinator_notes: str | None = None,
    actor: str = "coordinator",
) -> SupportAction:
    """Create a ServiceNow task for an approved alert, preserving failure state for safe retry."""
    existing = db.execute(
        select(SupportAction).where(SupportAction.alert_id == alert.id)
    ).scalar_one_or_none()

    if existing is not None and existing.servicenow_task_id and not existing.sync_error:
        return existing

    rec = alert.recommendation
    student = alert.student
    department = rec.suggested_department if rec else "Student Wellbeing"
    action_text = (
        rec.recommended_support_action
        if rec
        else f"Coordinator-approved outreach for {student.student_id}"
    )
    reason = rec.reason_for_recommendation if rec else alert.concise_summary

    payload = {
        "student_id": student.student_id,
        "alert_id": f"{demo_session_id or 'default'}::{alert.alert_code}",
        "suggested_department": department,
        "recommended_support_action": action_text,
        "reason_for_recommendation": reason,
        "operational_priority": alert.operational_priority,
        "coordinator_notes": coordinator_notes or alert.coordinator_notes or "",
        "approved_by_coordinator": True,
    }

    # Commit any pending DB changes before external HTTP/mock call
    db.commit()

    sn_result: dict[str, Any] | None = None
    error_msg: str | None = None
    try:
        sn_result = await anyio.to_thread.run_sync(
            _invoke_servicenow_with_mode,
            demo_session_id,
            create_support_task,
            payload,
        )
    except Exception as exc:
        error_msg = _sanitize_error_msg(exc)

    if existing is None:
        support_action = SupportAction(
            alert_id=alert.id,
            student_pk=student.id,
            demo_session_id=demo_session_id,
            assigned_department=department,
            short_description=action_text[:255],
            operational_priority=alert.operational_priority,
        )
        db.add(support_action)
    else:
        support_action = existing
        support_action.retry_count += 1

    if sn_result is not None:
        support_action.servicenow_task_id = sn_result["task_id"]
        support_action.servicenow_sys_id = sn_result.get("sys_id")
        support_action.assigned_department = sn_result.get("assigned_department", department)
        support_action.status = sn_result.get("status", "New")
        support_action.follow_up_notes = sn_result.get("follow_up_notes")
        support_action.mode = sn_result.get("mode", "mock")
        support_action.simulated = bool(sn_result.get("simulated", True))
        support_action.sync_error = None
        record_activity(
            db,
            entity_type="support_action",
            entity_id=sn_result["task_id"],
            action="servicenow_task_created",
            actor=actor,
            details={
                "alert_code": alert.alert_code,
                "department": support_action.assigned_department,
                "mode": support_action.mode,
                "simulated": support_action.simulated,
            },
            demo_session_id=demo_session_id,
        )
    else:
        settings = get_settings()
        eff_mode = "mock" if demo_session_id is not None else settings.trusted_servicenow_mode
        support_action.status = "Failed"
        support_action.mode = eff_mode
        support_action.simulated = eff_mode == "mock"
        support_action.sync_error = error_msg
        record_activity(
            db,
            entity_type="support_action",
            entity_id=alert.alert_code,
            action="servicenow_task_failed",
            actor="system",
            details={"error": error_msg},
            demo_session_id=demo_session_id,
        )

    db.commit()
    db.refresh(support_action)
    return support_action


_CLOSED_ACTION_STATUSES = ("Resolved", "Closed Incomplete", "Closed Skipped")


def list_support_actions(
    db: Session,
    demo_session_id: str | None = None,
    status_filter: str | None = None,
    queue_filter: str | None = None,
    priority_filter: str | None = None,
    department_filter: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> SupportActionListResponse:
    filters = [SupportAction.demo_session_id == demo_session_id]
    if status_filter:
        filters.append(SupportAction.status == status_filter)
    if queue_filter:
        normalized_queue = queue_filter.strip().lower()
        if normalized_queue == "active":
            filters.append(SupportAction.status.notin_(_CLOSED_ACTION_STATUSES))
        elif normalized_queue == "closed":
            filters.append(SupportAction.status.in_(_CLOSED_ACTION_STATUSES))
    if priority_filter:
        filters.append(SupportAction.operational_priority == priority_filter.strip().lower())
    if department_filter:
        filters.append(SupportAction.assigned_department == department_filter.strip())
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                Student.student_id.ilike(pattern),
                Student.name.ilike(pattern),
                EarlyWarningAlert.alert_code.ilike(pattern),
                SupportAction.servicenow_task_id.ilike(pattern),
                SupportAction.short_description.ilike(pattern),
                SupportAction.assigned_department.ilike(pattern),
            )
        )

    stmt = (
        select(
            SupportAction,
            Student.student_id,
            Student.name,
            EarlyWarningAlert.alert_code,
        )
        .join(Student, SupportAction.student_pk == Student.id)
        .join(EarlyWarningAlert, SupportAction.alert_id == EarlyWarningAlert.id)
        .where(*filters)
        .order_by(SupportAction.created_at.desc(), SupportAction.id.asc())
        .limit(limit)
        .offset(offset)
    )

    rows = db.execute(stmt).all()
    if offset == 0 and len(rows) < limit:
        total = len(rows)
    else:
        total = int(
            db.execute(
                select(func.count(SupportAction.id))
                .join(Student, SupportAction.student_pk == Student.id)
                .join(EarlyWarningAlert, SupportAction.alert_id == EarlyWarningAlert.id)
                .where(*filters)
            ).scalar_one()
        )

    items: list[SupportActionOut] = []
    for action, stu_id, stu_name, alert_code in rows:
        serialized = serialize_support_action(
            action,
            stu_id,
            student_name=stu_name,
            alert_code=alert_code,
        )
        if serialized is not None:
            items.append(serialized)
    return SupportActionListResponse(items=items, total=total)


def get_support_action_detail(
    db: Session,
    action_id: str,
    demo_session_id: str | None = None,
) -> SupportActionOut:
    row = db.execute(
        select(SupportAction, Student.student_id, Student.name, EarlyWarningAlert.alert_code)
        .join(Student, SupportAction.student_pk == Student.id)
        .join(EarlyWarningAlert, SupportAction.alert_id == EarlyWarningAlert.id)
        .where(
            SupportAction.id == action_id,
            SupportAction.demo_session_id == demo_session_id,
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Support action not found.")
    action, stu_id, stu_name, alert_code = row
    out = serialize_support_action(
        action,
        stu_id,
        student_name=stu_name,
        alert_code=alert_code,
    )
    assert out is not None
    return out


async def sync_support_action_status(
    db: Session,
    action_id: str,
    demo_session_id: str | None = None,
    follow_up_notes: str | None = None,
    actor: str = "coordinator",
) -> SupportActionOut:
    row = db.execute(
        select(SupportAction).where(
            SupportAction.id == action_id,
            SupportAction.demo_session_id == demo_session_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Support action not found.")

    if not row.servicenow_task_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Support action has no ServiceNow task ID yet. Use retry endpoint first.",
        )

    task_id = row.servicenow_task_id
    db.commit()

    try:
        sn_updated = await anyio.to_thread.run_sync(
            _invoke_servicenow_with_mode,
            demo_session_id,
            sync_support_task,
            task_id,
            follow_up_notes,
        )
    except KeyError:
        # In case mock store was cleared after restart, fall back to status update locally
        if row.simulated:
            sn_updated = {
                "status": "In Progress" if row.status in {"Open", "New", "Pending"} else "Resolved",
                "follow_up_notes": follow_up_notes or row.follow_up_notes,
            }
        else:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="ServiceNow task not found on remote instance.",
            )
    except Exception as exc:
        row.sync_error = _sanitize_error_msg(exc)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"ServiceNow synchronization failed: {type(exc).__name__}",
        )

    row.status = sn_updated.get("status", row.status)
    if sn_updated.get("sys_id"):
        row.servicenow_sys_id = sn_updated["sys_id"]
    if sn_updated.get("assigned_department"):
        row.assigned_department = sn_updated["assigned_department"]
    if sn_updated.get("operational_priority"):
        row.operational_priority = sn_updated["operational_priority"]
    if sn_updated.get("follow_up_notes") is not None:
        row.follow_up_notes = sn_updated["follow_up_notes"]
    row.sync_error = None

    record_activity(
        db,
        entity_type="support_action",
        entity_id=task_id,
        action="servicenow_task_synced",
        actor=actor,
        details={
            "new_status": row.status,
            "assigned_department": row.assigned_department,
            "mode": row.mode,
            "simulated": row.simulated,
            "follow_up_notes": row.follow_up_notes,
        },
        demo_session_id=demo_session_id,
    )
    db.commit()
    db.refresh(row)
    stu = db.get(Student, row.student_pk)
    al = db.get(EarlyWarningAlert, row.alert_id)
    out = serialize_support_action(
        row,
        stu.student_id if stu else "UNKNOWN",
        student_name=stu.name if stu else None,
        alert_code=al.alert_code if al else None,
    )
    assert out is not None
    return out


async def retry_failed_support_action(
    db: Session,
    action_id: str,
    demo_session_id: str | None = None,
    actor: str = "coordinator",
) -> SupportActionOut:
    row = db.execute(
        select(SupportAction).where(
            SupportAction.id == action_id,
            SupportAction.demo_session_id == demo_session_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Support action not found.")

    alert = db.execute(
        select(EarlyWarningAlert)
        .options(
            joinedload(EarlyWarningAlert.student),
            joinedload(EarlyWarningAlert.recommendation),
        )
        .where(EarlyWarningAlert.id == row.alert_id)
    ).scalar_one()

    updated = await create_or_retry_support_action(
        db, alert, demo_session_id=demo_session_id, actor=actor
    )
    out = serialize_support_action(
        updated,
        alert.student.student_id,
        student_name=alert.student.name,
        alert_code=alert.alert_code,
    )
    assert out is not None
    return out
