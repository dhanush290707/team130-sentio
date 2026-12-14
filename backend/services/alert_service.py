"""Alert lifecycle management service (retrieve, filter, modify, approve, dismiss)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import asc, case, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload, load_only

from backend.models import ActivityLog, EarlyWarningAlert, Student, SupportAction
from backend.schemas import (
    AlertActivityListResponse,
    AlertApproveResponse,
    AlertDetail,
    AlertListResponse,
    RecommendationOut,
    RecommendationPatchRequest,
)
from backend.services.serializers import (
    record_activity,
    serialize_activity,
    serialize_alert_detail,
    serialize_alert_summary,
    serialize_recommendation,
    serialize_support_action,
)
from backend.services.servicenow_service import create_or_retry_support_action


def _get_alert_or_404(
    db: Session,
    alert_id: str,
    demo_session_id: str | None = None,
) -> EarlyWarningAlert:
    stmt = (
        select(EarlyWarningAlert)
        .options(
            joinedload(EarlyWarningAlert.student),
            joinedload(EarlyWarningAlert.recommendation),
            joinedload(EarlyWarningAlert.support_action),
        )
        .where(
            or_(
                EarlyWarningAlert.id == alert_id,
                EarlyWarningAlert.alert_code == alert_id,
            ),
            EarlyWarningAlert.demo_session_id == demo_session_id,
        )
    )
    alert = db.execute(stmt).scalar_one_or_none()
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    return alert


def list_alerts(
    db: Session,
    demo_session_id: str | None = None,
    review_status: str | None = None,
    priority: str | None = None,
    department: str | None = None,
    search: str | None = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> AlertListResponse:
    filters = [EarlyWarningAlert.demo_session_id == demo_session_id]

    if review_status:
        filters.append(EarlyWarningAlert.human_review_status == review_status)
    if priority:
        filters.append(EarlyWarningAlert.operational_priority == priority)
    if department:
        filters.append(Student.department == department)
    search_active = bool(search and search.strip())
    if search_active:
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                Student.name.ilike(pattern),
                Student.student_id.ilike(pattern),
                EarlyWarningAlert.alert_code.ilike(pattern),
                EarlyWarningAlert.alert_title.ilike(pattern),
                EarlyWarningAlert.concise_summary.ilike(pattern),
                SupportAction.servicenow_task_id.ilike(pattern),
            )
        )

    priority_weight = case(
        (EarlyWarningAlert.operational_priority == "high", 3),
        (EarlyWarningAlert.operational_priority == "medium", 2),
        (EarlyWarningAlert.operational_priority == "low", 1),
        (EarlyWarningAlert.operational_priority == "none", 0),
        else_=-1,
    )
    sort_col = {
        "created_at": EarlyWarningAlert.created_at,
        "updated_at": EarlyWarningAlert.updated_at,
        "operational_priority": priority_weight,
        "human_review_status": EarlyWarningAlert.human_review_status,
    }.get(sort_by, EarlyWarningAlert.created_at)

    order_fn = asc if sort_order.lower() == "asc" else desc
    order_clauses = [order_fn(sort_col)]
    if sort_by == "operational_priority":
        # Longest-waiting alerts first within the same priority tier
        order_clauses.append(EarlyWarningAlert.created_at.asc())
    elif sort_by != "created_at":
        order_clauses.append(EarlyWarningAlert.created_at.desc())
    order_clauses.append(EarlyWarningAlert.id.asc())

    stmt = (
        select(EarlyWarningAlert)
        .join(Student, EarlyWarningAlert.student_pk == Student.id)
    )
    if search_active:
        stmt = stmt.outerjoin(SupportAction, SupportAction.alert_id == EarlyWarningAlert.id)
    stmt = (
        stmt.options(
            load_only(
                EarlyWarningAlert.id,
                EarlyWarningAlert.alert_code,
                EarlyWarningAlert.student_pk,
                EarlyWarningAlert.alert_title,
                EarlyWarningAlert.concise_summary,
                EarlyWarningAlert.operational_priority,
                EarlyWarningAlert.human_review_status,
                EarlyWarningAlert.ai_inference_mode,
                EarlyWarningAlert.triggered_rules,
                EarlyWarningAlert.created_at,
                EarlyWarningAlert.updated_at,
            ),
            joinedload(EarlyWarningAlert.student).load_only(
                Student.id,
                Student.student_id,
                Student.name,
                Student.department,
                Student.consent_engagement_tracking,
            ),
        )
        .where(*filters)
        .order_by(*order_clauses)
        .limit(limit)
        .offset(offset)
    )
    rows = db.execute(stmt).scalars().all()

    if offset == 0 and len(rows) < limit:
        total = len(rows)
    else:
        count_stmt = select(func.count(EarlyWarningAlert.id)).join(
            Student, EarlyWarningAlert.student_pk == Student.id
        )
        if search_active:
            count_stmt = count_stmt.outerjoin(
                SupportAction, SupportAction.alert_id == EarlyWarningAlert.id
            )
        total = int(db.execute(count_stmt.where(*filters)).scalar_one())

    return AlertListResponse(
        items=[serialize_alert_summary(a) for a in rows],
        total=total,
    )


def get_alert_detail(
    db: Session,
    alert_id: str,
    demo_session_id: str | None = None,
) -> AlertDetail:
    alert = _get_alert_or_404(db, alert_id, demo_session_id=demo_session_id)
    return serialize_alert_detail(alert)


def modify_recommendation(
    db: Session,
    alert_id: str,
    patch: RecommendationPatchRequest,
    demo_session_id: str | None = None,
    actor: str = "coordinator",
) -> RecommendationOut:
    alert = _get_alert_or_404(db, alert_id, demo_session_id=demo_session_id)
    if alert.human_review_status != "pending_coordinator_review":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot modify recommendation when alert status is '{alert.human_review_status}'.",
        )
    if alert.recommendation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recommendation not found for this alert.",
        )

    rec = alert.recommendation
    rec_changed = False
    if patch.recommended_support_action is not None:
        cleaned_action = patch.recommended_support_action.strip()
        if cleaned_action != rec.recommended_support_action:
            rec.recommended_support_action = cleaned_action
            rec_changed = True
    if patch.suggested_department is not None:
        cleaned_dept = patch.suggested_department.strip()
        if cleaned_dept != rec.suggested_department:
            rec.suggested_department = cleaned_dept
            rec_changed = True
    if patch.reason_for_recommendation is not None:
        cleaned_reason = patch.reason_for_recommendation.strip()
        if cleaned_reason != rec.reason_for_recommendation:
            rec.reason_for_recommendation = cleaned_reason
            rec_changed = True

    priority_changed = False
    if patch.operational_priority is not None and patch.operational_priority != alert.operational_priority:
        reason = (patch.priority_change_reason or "").strip()
        if len(reason) < 3:
            raise HTTPException(
                status_code=422,
                detail="A documented reason (min 3 characters) is required when changing operational priority.",
            )
        previous_priority = alert.operational_priority
        alert.operational_priority = patch.operational_priority
        priority_changed = True
        record_activity(
            db,
            entity_type="alert",
            entity_id=alert.alert_code,
            action="priority_overridden",
            actor=actor,
            details={
                "coordinator_username": actor,
                "previous_priority": previous_priority,
                "new_priority": alert.operational_priority,
                "reason": reason,
            },
            demo_session_id=demo_session_id,
        )

    if rec_changed or priority_changed:
        rec.modified_by_coordinator = True
    if rec_changed:
        record_activity(
            db,
            entity_type="recommendation",
            entity_id=alert.alert_code,
            action="recommendation_modified",
            actor=actor,
            details={"suggested_department": rec.suggested_department},
            demo_session_id=demo_session_id,
        )

    db.commit()
    db.refresh(rec)
    db.refresh(alert)
    out = serialize_recommendation(rec, operational_priority=alert.operational_priority)
    assert out is not None
    return out


def get_alert_activity(
    db: Session,
    alert_id: str,
    demo_session_id: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> AlertActivityListResponse:
    """Retrieve paginated audit events associated with a specific alert and its support action."""
    alert = db.execute(
        select(EarlyWarningAlert)
        .options(joinedload(EarlyWarningAlert.support_action))
        .where(
            or_(
                EarlyWarningAlert.id == alert_id,
                EarlyWarningAlert.alert_code == alert_id,
            ),
            EarlyWarningAlert.demo_session_id == demo_session_id,
        )
    ).scalar_one_or_none()
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")

    entity_ids = [alert.alert_code, alert.id]
    if alert.support_action is not None:
        entity_ids.append(alert.support_action.id)
        if alert.support_action.servicenow_task_id:
            entity_ids.append(alert.support_action.servicenow_task_id)

    filters = [
        ActivityLog.demo_session_id == demo_session_id,
        ActivityLog.entity_id.in_(entity_ids),
    ]
    rows = db.execute(
        select(ActivityLog)
        .where(*filters)
        .order_by(ActivityLog.created_at.desc(), ActivityLog.id.asc())
        .limit(limit)
        .offset(offset)
    ).scalars().all()

    if offset == 0 and len(rows) < limit:
        total = len(rows)
    else:
        total = int(
            db.execute(select(func.count(ActivityLog.id)).where(*filters)).scalar_one()
        )

    return AlertActivityListResponse(
        items=[serialize_activity(row) for row in rows],
        total=total,
    )


async def approve_alert(
    db: Session,
    alert_id: str,
    coordinator_notes: str | None = None,
    demo_session_id: str | None = None,
    actor: str = "coordinator",
    actor_role: str = "coordinator",
) -> AlertApproveResponse:
    alert = _get_alert_or_404(db, alert_id, demo_session_id=demo_session_id)
    if alert.human_review_status in {"dismissed", "superseded"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot approve an alert with status '{alert.human_review_status}'.",
        )
    if alert.human_review_status == "approved":
        if alert.support_action is not None and not alert.support_action.sync_error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Alert has already been approved and linked to a ServiceNow task.",
            )

    alert.human_review_status = "approved"
    if coordinator_notes is not None:
        alert.coordinator_notes = coordinator_notes.strip()
    alert.reviewed_at = datetime.now(timezone.utc)

    record_activity(
        db,
        entity_type="alert",
        entity_id=alert.alert_code,
        action="alert_approved",
        actor=actor,
        details={
            "coordinator_username": actor,
            "coordinator_role": actor_role,
            "coordinator_notes": alert.coordinator_notes or "",
        },
        demo_session_id=demo_session_id,
    )
    db.commit()

    support_action = await create_or_retry_support_action(
        db,
        alert,
        demo_session_id=demo_session_id,
        coordinator_notes=coordinator_notes,
        actor=actor,
    )

    refreshed_alert = _get_alert_or_404(db, alert.id, demo_session_id=demo_session_id)
    action_out = serialize_support_action(
        support_action,
        refreshed_alert.student.student_id,
        student_name=refreshed_alert.student.name,
        alert_code=refreshed_alert.alert_code,
    )
    assert action_out is not None
    return AlertApproveResponse(
        alert=serialize_alert_detail(refreshed_alert),
        support_action=action_out,
    )


def dismiss_alert(
    db: Session,
    alert_id: str,
    coordinator_notes: str,
    demo_session_id: str | None = None,
    actor: str = "coordinator",
    actor_role: str = "coordinator",
) -> AlertDetail:
    alert = _get_alert_or_404(db, alert_id, demo_session_id=demo_session_id)
    if alert.human_review_status != "pending_coordinator_review":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot dismiss alert in status '{alert.human_review_status}'.",
        )

    alert.human_review_status = "dismissed"
    alert.coordinator_notes = coordinator_notes.strip()
    alert.reviewed_at = datetime.now(timezone.utc)

    record_activity(
        db,
        entity_type="alert",
        entity_id=alert.alert_code,
        action="alert_dismissed",
        actor=actor,
        details={
            "coordinator_username": actor,
            "coordinator_role": actor_role,
            "coordinator_notes": alert.coordinator_notes,
        },
        demo_session_id=demo_session_id,
    )
    db.commit()
    db.refresh(alert)
    return serialize_alert_detail(alert)
