"""Alert lifecycle management service (retrieve, filter, modify, approve, dismiss)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import asc, desc, or_, select
from sqlalchemy.orm import Session, joinedload

from backend.models import EarlyWarningAlert, Student
from backend.schemas import (
    AlertApproveResponse,
    AlertDetail,
    AlertListResponse,
    RecommendationOut,
    RecommendationPatchRequest,
)
from backend.services.serializers import (
    record_activity,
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
    stmt = (
        select(EarlyWarningAlert)
        .join(Student, EarlyWarningAlert.student_pk == Student.id)
        .options(joinedload(EarlyWarningAlert.student))
        .where(EarlyWarningAlert.demo_session_id == demo_session_id)
    )

    if review_status:
        stmt = stmt.where(EarlyWarningAlert.human_review_status == review_status)
    if priority:
        stmt = stmt.where(EarlyWarningAlert.operational_priority == priority)
    if department:
        stmt = stmt.where(Student.department == department)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Student.name.ilike(pattern),
                Student.student_id.ilike(pattern),
                EarlyWarningAlert.alert_title.ilike(pattern),
                EarlyWarningAlert.concise_summary.ilike(pattern),
            )
        )

    sort_col = {
        "created_at": EarlyWarningAlert.created_at,
        "updated_at": EarlyWarningAlert.updated_at,
        "operational_priority": EarlyWarningAlert.operational_priority,
        "human_review_status": EarlyWarningAlert.human_review_status,
    }.get(sort_by, EarlyWarningAlert.created_at)

    order_fn = asc if sort_order.lower() == "asc" else desc
    all_rows = db.execute(stmt.order_by(order_fn(sort_col))).scalars().all()
    sliced = all_rows[offset : offset + limit]
    return AlertListResponse(
        items=[serialize_alert_summary(a) for a in sliced],
        total=len(all_rows),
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
    if patch.recommended_support_action is not None:
        rec.recommended_support_action = patch.recommended_support_action.strip()
    if patch.suggested_department is not None:
        rec.suggested_department = patch.suggested_department.strip()
    if patch.reason_for_recommendation is not None:
        rec.reason_for_recommendation = patch.reason_for_recommendation.strip()
    rec.modified_by_coordinator = True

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
    out = serialize_recommendation(rec)
    assert out is not None
    return out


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
    action_out = serialize_support_action(support_action, refreshed_alert.student.student_id)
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
