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


_CONSENT_RESTRICTED_NOTICE = (
    "Academic engagement observations are restricted because student consent "
    "for engagement tracking is absent or withdrawn."
)


def _sanitize_engagement_history(student: Student) -> dict[str, Any]:
    """Never expose engagement observations when consent is absent or withdrawn."""
    if not student.consent_engagement_tracking:
        return {
            "consent_granted": False,
            "restriction_notice": _CONSENT_RESTRICTED_NOTICE,
            "weekly_observations": [],
        }
    history = dict(student.engagement_history or {})
    raw_weeks = history.get("weekly_observations")
    if isinstance(raw_weeks, list):
        sanitized_weeks: list[dict[str, Any]] = []
        for week in raw_weeks:
            if not isinstance(week, dict):
                continue
            if week.get("consent_status") is False or week.get("observation_available") is False:
                sanitized_weeks.append(
                    {
                        "week_date": week.get("week_date"),
                        "consent_status": bool(week.get("consent_status", False)),
                        "observation_available": False,
                        "attendance_rate": None,
                        "lms_activity": None,
                        "assignment_completion_rate": None,
                        "academic_performance": None,
                    }
                )
            else:
                sanitized_weeks.append(week)
        history["weekly_observations"] = sanitized_weeks
    return history


def serialize_student_detail(student: Student, active_alerts_count: int = 0) -> StudentDetail:
    return StudentDetail(
        **serialize_student_summary(student, active_alerts_count).model_dump(),
        engagement_history=_sanitize_engagement_history(student),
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


def serialize_recommendation(
    rec: Recommendation | None,
    operational_priority: str | None = None,
) -> RecommendationOut | None:
    if rec is None:
        return None
    resolved_priority = operational_priority
    if resolved_priority is None and rec.alert is not None:
        resolved_priority = rec.alert.operational_priority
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
        operational_priority=resolved_priority,
        updated_at=rec.updated_at,
    )


def serialize_support_action(
    action: SupportAction | None,
    student_id: str,
    student_name: str | None = None,
    alert_code: str | None = None,
) -> SupportActionOut | None:
    if action is None:
        return None
    return SupportActionOut(
        id=action.id,
        alert_id=action.alert_id,
        alert_code=alert_code,
        student_id=student_id,
        student_name=student_name,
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


_SUPPORT_REQUEST_RULE_IDS = frozenset(
    {
        "RULE_REPEATED_REQUESTS",
        "RULE_UNRESOLVED_REQUESTS",
        "RULE_ASSISTANCE_DELAY",
        "RULE_EXPLICIT_ACADEMIC_DIFFICULTY",
        "RULE_HISTORICAL_RESOLVED_NEED",
    }
)
_ENGAGEMENT_RULE_IDS = frozenset({"RULE_CONSENT_ENGAGEMENT_CHANGE"})


def classify_signal_source(triggered_rules: list[dict[str, Any]] | None) -> str:
    """Derive a non-clinical signal-source label strictly from actual rule_ids."""
    if not triggered_rules:
        return "unclassified"
    rule_ids = {
        str(rule.get("rule_id") or "").strip()
        for rule in triggered_rules
        if isinstance(rule, dict) and rule.get("rule_id")
    }
    has_support = bool(rule_ids & _SUPPORT_REQUEST_RULE_IDS)
    has_engagement = bool(rule_ids & _ENGAGEMENT_RULE_IDS)
    if has_support and has_engagement:
        return "mixed"
    if has_support:
        return "support_request"
    if has_engagement:
        return "engagement_observation"
    return "unclassified"


def _filter_rules_for_consent(
    rules: list[dict[str, Any]] | None,
    consent_granted: bool,
) -> list[dict[str, Any]]:
    raw = list(rules or [])
    if consent_granted:
        return raw
    return [
        rule
        for rule in raw
        if not (isinstance(rule, dict) and rule.get("rule_id") == "RULE_CONSENT_ENGAGEMENT_CHANGE")
    ]


def serialize_alert_summary(alert: EarlyWarningAlert) -> AlertSummary:
    student = alert.student
    consent_granted = bool(student.consent_engagement_tracking)
    triggered_rules = _filter_rules_for_consent(alert.triggered_rules, consent_granted)
    summary_text = alert.concise_summary
    if not consent_granted and not triggered_rules:
        summary_text = _CONSENT_RESTRICTED_NOTICE
    return AlertSummary(
        id=alert.id,
        alert_code=alert.alert_code,
        student_id=student.student_id,
        student_name=student.name,
        department=student.department,
        alert_title=alert.alert_title,
        concise_summary=summary_text,
        operational_priority=alert.operational_priority,
        human_review_status=alert.human_review_status,
        ai_inference_mode=alert.ai_inference_mode,
        triggered_rules_count=len(triggered_rules),
        signal_source=classify_signal_source(triggered_rules),
        created_at=alert.created_at,
        updated_at=alert.updated_at,
    )


def serialize_alert_detail(alert: EarlyWarningAlert) -> AlertDetail:
    summary = serialize_alert_summary(alert)
    consent_granted = bool(alert.student.consent_engagement_tracking)
    triggered_rules = _filter_rules_for_consent(alert.triggered_rules, consent_granted)

    supporting_observations = list(alert.supporting_observations or [])
    timeline = list(alert.relevant_activity_timeline or [])
    info_sources = list(alert.information_sources or [])
    reported_facts = dict(alert.student_reported_facts or {})
    ml_demo = dict(alert.ml_demonstration_results or {})

    if not consent_granted:
        # Exclude restricted consented-engagement observations across every serialized alert field
        supporting_observations = [
            obs
            for rule in triggered_rules
            for obs in (rule.get("supporting_observations") or [])
        ] or [
            obs
            for obs in supporting_observations
            if "engagement" not in obs.lower()
            and "lms" not in obs.lower()
            and "attendance" not in obs.lower()
        ]
        timeline = [
            ev
            for ev in timeline
            if not (isinstance(ev, dict) and "engagement" in str(ev.get("source", "")).lower())
        ]
        info_sources = [
            src for src in info_sources if "engagement" not in str(src).lower()
        ]
        if "historical_engagement_analysis" in reported_facts:
            reported_facts["historical_engagement_analysis"] = {
                "consent_granted": False,
                "restriction_notice": _CONSENT_RESTRICTED_NOTICE,
            }
        features = dict(ml_demo.get("features_evaluated") or {})
        features.pop("engagement_drop_pct", None)
        features.pop("attendance_rate_current", None)
        if features or "features_evaluated" in ml_demo:
            ml_demo["features_evaluated"] = features
        ml_demo["engagement_consent_restricted"] = True

    return AlertDetail(
        **summary.model_dump(),
        coordinator_notes=alert.coordinator_notes,
        reviewed_at=alert.reviewed_at,
        triggered_rules=triggered_rules,
        supporting_observations=supporting_observations,
        relevant_activity_timeline=timeline,
        information_sources=info_sources,
        student_reported_facts=reported_facts,
        ml_demonstration_results=ml_demo,
        recommendation=serialize_recommendation(
            alert.recommendation, operational_priority=alert.operational_priority
        ),
        support_action=serialize_support_action(
            alert.support_action,
            alert.student.student_id,
            student_name=alert.student.name,
            alert_code=alert.alert_code,
        ),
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
