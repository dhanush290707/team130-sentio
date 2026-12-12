"""Dashboard and Impact metrics aggregation service for Sentio."""

from __future__ import annotations

from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import (
    ActivityLog,
    EarlyWarningAlert,
    Student,
    SupportAction,
    SupportRequest,
)
from backend.schemas import DashboardResponse, ImpactComparisonItem, ImpactResponse
from backend.services.serializers import serialize_activity


def get_dashboard_metrics(
    db: Session,
    demo_session_id: str | None = None,
) -> DashboardResponse:
    """Aggregate operational metrics for the Wellbeing Coordinator dashboard."""
    total_students = db.execute(
        select(func.count(Student.id)).where(Student.demo_session_id == demo_session_id)
    ).scalar_one()

    alerts = db.execute(
        select(EarlyWarningAlert).where(EarlyWarningAlert.demo_session_id == demo_session_id)
    ).scalars().all()

    pending_reviews = sum(1 for a in alerts if a.human_review_status == "pending_coordinator_review")
    approved_alerts = sum(1 for a in alerts if a.human_review_status == "approved")
    dismissed_alerts = sum(1 for a in alerts if a.human_review_status == "dismissed")

    priority_counts = Counter(a.operational_priority for a in alerts)
    priority_distribution = {
        "high": priority_counts.get("high", 0),
        "medium": priority_counts.get("medium", 0),
        "low": priority_counts.get("low", 0),
    }

    students = db.execute(
        select(Student).where(Student.demo_session_id == demo_session_id)
    ).scalars().all()
    dept_counts = Counter(s.department for s in students)

    unresolved_requests = db.execute(
        select(func.count(SupportRequest.id)).where(
            SupportRequest.demo_session_id == demo_session_id,
            SupportRequest.status.in_(["open", "in_progress"]),
        )
    ).scalar_one()

    actions = db.execute(
        select(SupportAction).where(SupportAction.demo_session_id == demo_session_id)
    ).scalars().all()
    # Closed Incomplete and Closed Skipped are terminal non-completed states, not Resolved
    completed_actions = sum(1 for act in actions if act.status == "Resolved")
    active_actions = sum(
        1
        for act in actions
        if act.status not in {"Resolved", "Closed Incomplete", "Closed Skipped", "Failed"}
    )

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
        total_students=int(total_students),
        total_alerts=len(alerts),
        pending_reviews=pending_reviews,
        approved_alerts=approved_alerts,
        dismissed_alerts=dismissed_alerts,
        unresolved_support_requests=int(unresolved_requests),
        active_support_actions=active_actions,
        completed_support_actions=completed_actions,
        priority_distribution=priority_distribution,
        department_distribution=dict(sorted(dept_counts.items())),
        support_trends=support_trends,
        recent_activity=[serialize_activity(log) for log in recent_logs],
    )


def get_impact_metrics(
    db: Session,
    demo_session_id: str | None = None,
) -> ImpactResponse:
    """Compute operational latency metrics and clearly labelled simulated comparisons."""
    unresolved_reqs = db.execute(
        select(SupportRequest).where(
            SupportRequest.demo_session_id == demo_session_id,
            SupportRequest.status.in_(["open", "in_progress"]),
        )
    ).scalars().all()

    avg_wait = (
        round(sum(r.days_waiting for r in unresolved_reqs) / len(unresolved_reqs), 1)
        if unresolved_reqs
        else 0.0
    )

    total_alerts = db.execute(
        select(func.count(EarlyWarningAlert.id)).where(
            EarlyWarningAlert.demo_session_id == demo_session_id
        )
    ).scalar_one()

    approved_actions = db.execute(
        select(func.count(SupportAction.id)).where(
            SupportAction.demo_session_id == demo_session_id,
            SupportAction.sync_error.is_(None),
        )
    ).scalar_one()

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
        total_alerts_processed=int(total_alerts),
        coordinator_approved_actions=int(approved_actions),
        comparisons=comparisons,
    )
