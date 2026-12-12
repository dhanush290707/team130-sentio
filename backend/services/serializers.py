"""Shared ORM-to-Pydantic serializers and activity logging helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend.models import (
    ActivityLog,
    EarlyWarningAlert,
    Recommendation,
    Student,
    SupportAction,
)
from backend.schemas import (
    ActivityItem,
    AlertDetail,
    AlertSummary,
    RecommendationOut,
    StudentDetail,
    StudentObservationOut,
    StudentSummary,
    SupportActionOut,
    SupportRequestOut,
)


def parse_iso_datetime(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def record_activity(
    db: Session,
    entity_type: str,
    entity_id: str,
    action: str,
    actor: str = "system",
    details: dict[str, Any] | None = None,
    demo_session_id: str | None = None,
) -> ActivityLog:
    entry = ActivityLog(
        demo_session_id=demo_session_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor=actor,
        details=details or {},
    )
    db.add(entry)
    return entry


def serialize_student_summary(student: Student, active_alerts_count: int = 0) -> StudentSummary:
    return StudentSummary(
        id=student.id,
        student_id=student.student_id,
        name=student.name,
        department=student.department,
        year_of_study=student.year_of_study,
        scenario_category=student.scenario_category,
        consent_engagement_tracking=student.consent_engagement_tracking,
        unresolved_requests_count=student.unresolved_requests_count,
        max_days_waiting=student.max_days_waiting,
        previous_support_interactions=student.previous_support_interactions,
        active_alerts_count=active_alerts_count,
        is_synthetic=student.is_synthetic,
    )


def serialize_student_detail(student: Student, active_alerts_count: int = 0) -> StudentDetail:
    return StudentDetail(
        **serialize_student_summary(student, active_alerts_count).model_dump(),
        engagement_history=student.engagement_history or {},
        observations=[
            StudentObservationOut(
                id=obs.id,
                checkin_id=obs.checkin_id,
                observed_at=obs.observed_at,
                feedback_text=obs.feedback_text,
                self_reported_academic_difficulties=obs.self_reported_academic_difficulties or [],
                explicit_assistance_requested=obs.explicit_assistance_requested,
                requested_assistance_type=obs.requested_assistance_type,
                nlp_analysis=obs.nlp_analysis or {},
            )
            for obs in student.observations
        ],
        support_requests=[
            SupportRequestOut(
                id=req.id,
                request_id=req.request_id,
                category=req.category,
                department=req.department,
                status=req.status,
                days_waiting=req.days_waiting,
                created_at=req.created_at,
                resolved_at=req.resolved_at,
            )
            for req in student.support_requests
        ],
        created_at=student.created_at,
        updated_at=student.updated_at,
    )


def serialize_recommendation(rec: Recommendation | None) -> RecommendationOut | None:
    if rec is None:
        return None
    return RecommendationOut(
        id=rec.id,
        alert_id=rec.alert_id,
        recommended_support_action=rec.recommended_support_action,
        suggested_department=rec.suggested_department,
        reason_for_recommendation=rec.reason_for_recommendation,
        supporting_resource_references=rec.supporting_resource_references or [],
        relevant_limitations=rec.relevant_limitations,
        llm_mode=rec.llm_mode,
        modified_by_coordinator=rec.modified_by_coordinator,
        updated_at=rec.updated_at,
    )


def serialize_support_action(action: SupportAction | None, student_id: str) -> SupportActionOut | None:
    if action is None:
        return None
    return SupportActionOut(
        id=action.id,
        alert_id=action.alert_id,
        student_id=student_id,
        servicenow_task_id=action.servicenow_task_id,
        servicenow_sys_id=action.servicenow_sys_id,
        assigned_department=action.assigned_department,
        short_description=action.short_description,
        operational_priority=action.operational_priority,
        status=action.status,
        follow_up_notes=action.follow_up_notes,
        mode=action.mode,
        simulated=action.simulated,
        sync_error=action.sync_error,
        retry_count=action.retry_count,
        created_at=action.created_at,
        updated_at=action.updated_at,
    )


def serialize_alert_summary(alert: EarlyWarningAlert) -> AlertSummary:
    student = alert.student
    return AlertSummary(
        id=alert.id,
        alert_code=alert.alert_code,
        student_id=student.student_id,
        student_name=student.name,
        department=student.department,
        alert_title=alert.alert_title,
        concise_summary=alert.concise_summary,
        operational_priority=alert.operational_priority,
        human_review_status=alert.human_review_status,
        ai_inference_mode=alert.ai_inference_mode,
        triggered_rules_count=len(alert.triggered_rules or []),
        created_at=alert.created_at,
        updated_at=alert.updated_at,
    )


def serialize_alert_detail(alert: EarlyWarningAlert) -> AlertDetail:
    summary = serialize_alert_summary(alert)
    return AlertDetail(
        **summary.model_dump(),
        coordinator_notes=alert.coordinator_notes,
        reviewed_at=alert.reviewed_at,
        triggered_rules=alert.triggered_rules or [],
        supporting_observations=alert.supporting_observations or [],
        relevant_activity_timeline=alert.relevant_activity_timeline or [],
        information_sources=alert.information_sources or [],
        student_reported_facts=alert.student_reported_facts or {},
        ml_demonstration_results=alert.ml_demonstration_results or {},
        recommendation=serialize_recommendation(alert.recommendation),
        support_action=serialize_support_action(alert.support_action, alert.student.student_id),
    )


def serialize_activity(entry: ActivityLog) -> ActivityItem:
    return ActivityItem(
        id=entry.id,
        entity_type=entry.entity_type,
        entity_id=entry.entity_id,
        action=entry.action,
        actor=entry.actor,
        details=entry.details or {},
        created_at=entry.created_at,
    )
