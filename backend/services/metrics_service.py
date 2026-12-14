"""Dashboard and Impact metrics aggregation service for Sentio."""

from __future__ import annotations

from sqlalchemy import String, func, literal, select, union_all
from sqlalchemy.orm import Session

from backend.models import (
    ActivityLog,
    EarlyWarningAlert,
    Recommendation,
    Student,
    SupportAction,
    SupportRequest,
)
from backend.schemas import DashboardResponse, ImpactComparisonItem, ImpactResponse
from backend.services.serializers import (
    _filter_rules_for_consent,
    classify_signal_source,
    serialize_activity,
)

_NON_ACTIVE_ACTION_STATUSES = frozenset(
    {"Resolved", "Closed Incomplete", "Closed Skipped", "Failed"}
)


def get_dashboard_metrics(
    db: Session,
    demo_session_id: str | None = None,
) -> DashboardResponse:
    """Aggregate operational metrics for the Wellbeing Coordinator dashboard."""
    alert_agg = (
        select(
            literal("alert", String).label("metric_type"),
            EarlyWarningAlert.human_review_status.label("key_a"),
            EarlyWarningAlert.operational_priority.label("key_b"),
            func.count(EarlyWarningAlert.id).label("cnt"),
        )
        .where(EarlyWarningAlert.demo_session_id == demo_session_id)
        .group_by(
            EarlyWarningAlert.human_review_status,
            EarlyWarningAlert.operational_priority,
        )
    )
    student_agg = (
        select(
            literal("student_dept", String).label("metric_type"),
            Student.department.label("key_a"),
            literal("", String).label("key_b"),
            func.count(Student.id).label("cnt"),
        )
        .where(Student.demo_session_id == demo_session_id)
        .group_by(Student.department)
    )
    action_agg = (
        select(
            literal("support_action", String).label("metric_type"),
            SupportAction.status.label("key_a"),
            literal("", String).label("key_b"),
            func.count(SupportAction.id).label("cnt"),
        )
        .where(SupportAction.demo_session_id == demo_session_id)
        .group_by(SupportAction.status)
    )
    req_agg = (
        select(
            literal("unresolved_request", String).label("metric_type"),
            literal("open_or_in_progress", String).label("key_a"),
            literal("", String).label("key_b"),
            func.count(SupportRequest.id).label("cnt"),
        )
        .where(
            SupportRequest.demo_session_id == demo_session_id,
            SupportRequest.status.in_(["open", "in_progress"]),
        )
    )

    agg_rows = db.execute(union_all(alert_agg, student_agg, action_agg, req_agg)).all()

    total_students = 0
    total_alerts = 0
    pending_reviews = 0
    approved_alerts = 0
    dismissed_alerts = 0
    priority_distribution = {"high": 0, "medium": 0, "low": 0}
    dept_counts: dict[str, int] = {}
    unresolved_requests = 0
    active_actions = 0
    completed_actions = 0

    for metric_type, key_a, key_b, cnt in agg_rows:
        count_val = int(cnt or 0)
        if metric_type == "alert":
            total_alerts += count_val
            if key_a == "pending_coordinator_review":
                pending_reviews += count_val
            elif key_a == "approved":
                approved_alerts += count_val
            elif key_a == "dismissed":
                dismissed_alerts += count_val
            if key_b in priority_distribution:
                priority_distribution[key_b] += count_val
        elif metric_type == "student_dept":
            total_students += count_val
            dept_counts[key_a] = count_val
        elif metric_type == "support_action":
            # Closed Incomplete and Closed Skipped are terminal non-completed states, not Resolved
            if key_a == "Resolved":
                completed_actions += count_val
            elif key_a not in _NON_ACTIVE_ACTION_STATUSES:
                active_actions += count_val
        elif metric_type == "unresolved_request":
            unresolved_requests += count_val

    recent_logs = db.execute(
        select(ActivityLog)
        .where(ActivityLog.demo_session_id == demo_session_id)
        .order_by(ActivityLog.created_at.desc())
        .limit(15)
    ).scalars().all()

    # Operational support trend buckets by scenario category / alert status
    support_trends = [
        {"label": "Pending Review", "count": pending_reviews},
        {"label": "Approved & Routed", "count": approved_alerts},
        {"label": "Dismissed", "count": dismissed_alerts},
        {"label": "Active ServiceNow Tasks", "count": active_actions},
        {"label": "Resolved Tasks", "count": completed_actions},
    ]

    return DashboardResponse(
        total_students=total_students,
        total_alerts=total_alerts,
        pending_reviews=pending_reviews,
        approved_alerts=approved_alerts,
        dismissed_alerts=dismissed_alerts,
        unresolved_support_requests=unresolved_requests,
        active_support_actions=active_actions,
        completed_support_actions=completed_actions,
        priority_distribution=priority_distribution,
        department_distribution=dict(sorted(dept_counts.items())),
        support_trends=support_trends,
        recent_activity=[serialize_activity(log) for log in recent_logs],
    )


_SEEDED_PROVENANCE_MODES = frozenset(
    {
        "historical_seed",
        "refined_rule_seed",
        "refined_rule_refresh",
        "deterministic_seed",
    }
)
_FALLBACK_PROVENANCE_MODES = frozenset(
    {
        "deterministic_fallback",
        "no_resource_fallback",
        "missing_api_key",
        "fallback_due_to_validation",
    }
)


def _classify_provenance_bucket(raw_mode: str | None) -> str:
    clean = (raw_mode or "").strip()
    lower = clean.lower()
    if lower == "nvidia_nim" or lower.startswith("nvidia/"):
        return "nvidia_nim"
    if lower in _SEEDED_PROVENANCE_MODES:
        return "deterministic_seeded"
    if lower in _FALLBACK_PROVENANCE_MODES or lower.startswith("fallback_due_to_error"):
        return "rule_based_fallback"
    return "unverified"


def get_impact_metrics(
    db: Session,
    demo_session_id: str | None = None,
) -> ImpactResponse:
    """Compute operational aggregates, provenance, and clearly labelled simulated comparisons."""
    avg_wait_raw = db.execute(
        select(func.avg(SupportRequest.days_waiting)).where(
            SupportRequest.demo_session_id == demo_session_id,
            SupportRequest.status.in_(["open", "in_progress"]),
        )
    ).scalar_one()
    avg_wait = round(float(avg_wait_raw), 1) if avg_wait_raw is not None else 0.0

    # 1. Aggregate alert review statuses & AI provenance in a single grouped query
    effective_mode = func.coalesce(
        Recommendation.llm_mode,
        EarlyWarningAlert.ai_inference_mode,
        "unknown",
    )
    alert_rows = db.execute(
        select(
            EarlyWarningAlert.human_review_status,
            effective_mode,
            func.count(EarlyWarningAlert.id),
        )
        .outerjoin(Recommendation, Recommendation.alert_id == EarlyWarningAlert.id)
        .where(EarlyWarningAlert.demo_session_id == demo_session_id)
        .group_by(EarlyWarningAlert.human_review_status, effective_mode)
    ).all()

    total_alerts = 0
    reviewed_alerts = 0
    review_status_dist: dict[str, int] = {
        "pending_coordinator_review": 0,
        "approved": 0,
        "dismissed": 0,
        "superseded": 0,
    }
    ai_provenance_dist: dict[str, int] = {
        "nvidia_nim": 0,
        "deterministic_seeded": 0,
        "rule_based_fallback": 0,
        "unverified": 0,
    }
    ai_provenance_raw: dict[str, int] = {}

    for review_status, raw_mode, cnt in alert_rows:
        count_val = int(cnt or 0)
        total_alerts += count_val
        status_key = str(review_status or "unknown")
        review_status_dist[status_key] = review_status_dist.get(status_key, 0) + count_val
        if status_key in {"approved", "dismissed"}:
            reviewed_alerts += count_val

        mode_key = str(raw_mode or "unknown")
        ai_provenance_raw[mode_key] = ai_provenance_raw.get(mode_key, 0) + count_val
        bucket = _classify_provenance_bucket(mode_key)
        ai_provenance_dist[bucket] = ai_provenance_dist.get(bucket, 0) + count_val

    review_completion_pct = (
        round((reviewed_alerts / total_alerts) * 100.0, 1) if total_alerts > 0 else 0.0
    )

    # 2. Aggregate support actions by mode, department, status, and clean sync state
    action_rows = db.execute(
        select(
            SupportAction.mode,
            SupportAction.assigned_department,
            SupportAction.status,
            SupportAction.sync_error.is_(None),
            func.count(SupportAction.id),
        )
        .where(SupportAction.demo_session_id == demo_session_id)
        .group_by(
            SupportAction.mode,
            SupportAction.assigned_department,
            SupportAction.status,
            SupportAction.sync_error.is_(None),
        )
    ).all()

    approved_actions = 0
    dept_counts: dict[str, int] = {}
    action_source_dist: dict[str, int] = {
        "historical_seed": 0,
        "mock": 0,
        "live": 0,
    }
    action_status_dist: dict[str, int] = {
        "active": 0,
        "completed": 0,
        "other_closed": 0,
    }

    for mode_val, dept_val, status_val, no_sync_err, cnt in action_rows:
        count_val = int(cnt or 0)
        if no_sync_err:
            approved_actions += count_val
        dept_key = str(dept_val or "Unassigned")
        dept_counts[dept_key] = dept_counts.get(dept_key, 0) + count_val

        src_key = str(mode_val or "mock")
        action_source_dist[src_key] = action_source_dist.get(src_key, 0) + count_val

        if status_val == "Resolved":
            action_status_dist["completed"] += count_val
        elif status_val not in _NON_ACTIVE_ACTION_STATUSES:
            action_status_dist["active"] += count_val
        else:
            action_status_dist["other_closed"] += count_val

    # Sort support departments by descending count cleanly
    support_department_distribution = dict(
        sorted(dept_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    )

    # 3. Minimal column read (triggered_rules + consent) for accurate documented signal distribution
    rule_rows = db.execute(
        select(EarlyWarningAlert.triggered_rules, Student.consent_engagement_tracking)
        .join(Student, Student.id == EarlyWarningAlert.student_pk)
        .where(EarlyWarningAlert.demo_session_id == demo_session_id)
    ).all()
    signal_source_dist: dict[str, int] = {
        "support_request": 0,
        "engagement_observation": 0,
        "mixed": 0,
        "unclassified": 0,
    }
    for rules_json, consent in rule_rows:
        permitted_rules = _filter_rules_for_consent(rules_json, bool(consent))
        sig_key = classify_signal_source(permitted_rules)
        signal_source_dist[sig_key] = signal_source_dist.get(sig_key, 0) + 1

    comparisons = [
        ImpactComparisonItem(
            metric="Time to Identify Emerging Support Needs",
            before_sentio_baseline="14–21 days (reactive referral)",
            with_sentio_simulated="< 1 hour (automated rule + RAG surfacing)",
            unit="time",
            note="Simulated comparison against the competition scenario's 3-week bottleneck.",
        ),
        ImpactComparisonItem(
            metric="Time to Initiate Cross-Department Assistance",
            before_sentio_baseline="Up to 21 days across 12 fragmented offices",
            with_sentio_simulated="Same business day after coordinator approval",
            unit="time",
            note="Simulated workflow latency via ServiceNow Flow Designer routing.",
        ),
        ImpactComparisonItem(
            metric="Department Coordination Clarity",
            before_sentio_baseline="Manual email handoffs across departments",
            with_sentio_simulated="Single explainable brief + grounded resource refs",
            unit="workflow",
            note="Operational workflow improvement; not a clinical effectiveness metric.",
        ),
    ]

    return ImpactResponse(
        simulated=True,
        disclaimer=(
            "Simulated operational comparisons for the Sentio competition prototype. "
            "Does not represent measured real-world university or clinical outcomes."
        ),
        avg_unresolved_request_duration_days=avg_wait,
        estimated_time_to_identify_hours=0.5,
        estimated_time_to_initiate_assistance_hours=2.0,
        total_alerts_processed=total_alerts,
        coordinator_approved_actions=approved_actions,
        comparisons=comparisons,
        reviewed_alerts=reviewed_alerts,
        review_completion_rate_pct=review_completion_pct,
        review_status_distribution=review_status_dist,
        support_department_distribution=support_department_distribution,
        signal_source_distribution=signal_source_dist,
        ai_provenance_distribution=ai_provenance_dist,
        ai_provenance_raw=dict(sorted(ai_provenance_raw.items())),
        support_action_source_distribution=action_source_dist,
        support_action_status_distribution=action_status_dist,
    )
