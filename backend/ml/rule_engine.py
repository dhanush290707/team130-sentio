"""Transparent, configurable rule-based early warning detection for Sentio."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.ml.historical_analysis import analyze_engagement_history


@dataclass(frozen=True)
class RuleConfig:
    """Configurable thresholds for transparent rule-based detection.

    Attributes:
        repeated_requests_threshold: Minimum number of support requests triggering
            the repeated-requests rule (indicates fragmented or unaddressed needs).
        unresolved_requests_threshold: Minimum count of open/in-progress requests
            triggering the unresolved-requests rule.
        delay_days_threshold: Minimum days waiting on an unresolved request before
            flagging a service-delivery delay (well ahead of the 21-day bottleneck).
        engagement_drop_pct_threshold: Minimum percentage drop in consent-based LMS
            activity compared to the student's individual baseline.
        attendance_drop_threshold: Minimum absolute drop in consent-based attendance
            rate (0.0-1.0 scale) compared to the student's individual baseline.
        assignment_drop_threshold: Minimum absolute drop in assignment completion rate
            (0.0-1.0 scale) compared to the student's individual baseline.
        min_weeks_observed: Minimum valid weeks required before evaluating engagement trends.
        sustained_decline_weeks: Consecutive recent weeks required to confirm a sustained decline.
    """

    repeated_requests_threshold: int = 2
    unresolved_requests_threshold: int = 1
    delay_days_threshold: int = 7
    engagement_drop_pct_threshold: float = 25.0
    attendance_drop_threshold: float = 0.12
    assignment_drop_threshold: float = 0.15
    min_weeks_observed: int = 4
    sustained_decline_weeks: int = 2


def evaluate_rules(
    student_data: dict[str, Any],
    config: RuleConfig | None = None,
) -> list[dict[str, Any]]:
    """Evaluate transparent early-warning rules against a single student record.

    Args:
        student_data: Synthetic student dictionary containing support requests,
            voluntary check-ins, and consent-based engagement history.
        config: Optional RuleConfig overriding default thresholds.

    Returns:
        List of triggered rule dictionaries, each with rule_id, reason,
        supporting_observations, timestamps, and suggested_next_action.
    """
    cfg = config or RuleConfig()
    triggered: list[dict[str, Any]] = []

    support_requests = student_data.get("support_requests") or []
    unresolved_requests = [
        r for r in support_requests if r.get("status") in {"open", "in_progress"}
    ]
    checkins = student_data.get("voluntary_checkins") or []

    # 1. Repeated requests for assistance
    if len(support_requests) >= cfg.repeated_requests_threshold:
        depts = sorted({r.get("department", "Unknown") for r in support_requests})
        triggered.append(
            {
                "rule_id": "RULE_REPEATED_REQUESTS",
                "reason": (
                    f"Student submitted {len(support_requests)} support requests "
                    f"(threshold >= {cfg.repeated_requests_threshold})."
                ),
                "supporting_observations": [
                    f"Total support requests: {len(support_requests)}",
                    f"Departments involved: {', '.join(depts)}",
                ],
                "timestamps": [
                    r["created_at"] for r in support_requests if r.get("created_at")
                ],
                "suggested_next_action": (
                    "Consolidate open inquiries under a single Wellbeing Coordinator "
                    "review to prevent fragmented multi-department routing."
                ),
            }
        )

    # 2. Unresolved support requests
    if len(unresolved_requests) >= cfg.unresolved_requests_threshold:
        triggered.append(
            {
                "rule_id": "RULE_UNRESOLVED_REQUESTS",
                "reason": (
                    f"Student has {len(unresolved_requests)} unresolved support "
                    f"request(s) (threshold >= {cfg.unresolved_requests_threshold})."
                ),
                "supporting_observations": [
                    f"Request {r.get('request_id', 'N/A')} ({r.get('category', 'Support')}) "
                    f"status is '{r.get('status')}'"
                    for r in unresolved_requests
                ],
                "timestamps": [
                    r["created_at"] for r in unresolved_requests if r.get("created_at")
                ],
                "suggested_next_action": (
                    "Review pending request ownership and confirm whether an interim "
                    "advisor check-in is needed."
                ),
            }
        )

    # 3. Delays in receiving assistance
    delayed = [
        r
        for r in unresolved_requests
        if int(r.get("days_waiting", 0)) >= cfg.delay_days_threshold
    ]
    if delayed:
        max_wait = max(int(r.get("days_waiting", 0)) for r in delayed)
        triggered.append(
            {
                "rule_id": "RULE_ASSISTANCE_DELAY",
                "reason": (
                    f"Unresolved support request waiting {max_wait} days "
                    f"(threshold >= {cfg.delay_days_threshold} days)."
                ),
                "supporting_observations": [
                    f"Request {r.get('request_id', 'N/A')} waiting {r.get('days_waiting')} days "
                    f"in {r.get('department', 'Unknown')}"
                    for r in delayed
                ],
                "timestamps": [r["created_at"] for r in delayed if r.get("created_at")],
                "suggested_next_action": (
                    "Prioritize coordinator follow-up to prevent a 3-week appointment delay."
                ),
            }
        )

    # 4. Explicitly reported academic difficulties or assistance requests
    difficulty_checkins = [
        c
        for c in checkins
        if c.get("self_reported_academic_difficulties")
        or c.get("explicit_assistance_requested")
    ]
    if difficulty_checkins:
        observations: list[str] = []
        for c in difficulty_checkins:
            diffs = c.get("self_reported_academic_difficulties") or []
            if diffs:
                observations.append(
                    f"Self-reported difficulties: {', '.join(diffs)}"
                )
            if c.get("explicit_assistance_requested"):
                assist = c.get("requested_assistance_type") or "General Support"
                observations.append(f"Explicitly requested assistance: {assist}")
        triggered.append(
            {
                "rule_id": "RULE_EXPLICIT_ACADEMIC_DIFFICULTY",
                "reason": "Student explicitly reported academic difficulties or requested assistance.",
                "supporting_observations": observations,
                "timestamps": [
                    c["timestamp"] for c in difficulty_checkins if c.get("timestamp")
                ],
                "suggested_next_action": (
                    "Offer targeted academic support or peer tutoring aligned with the "
                    "student's requested assistance."
                ),
            }
        )

    # 5. Sustained changes in consent-based engagement information
    history_analysis = analyze_engagement_history(
        student_data,
        min_weeks_observed=cfg.min_weeks_observed,
        sustained_weeks=cfg.sustained_decline_weeks,
        lms_drop_pct_threshold=cfg.engagement_drop_pct_threshold,
        attendance_drop_threshold=cfg.attendance_drop_threshold,
        assignment_drop_threshold=cfg.assignment_drop_threshold,
    )
    if (
        history_analysis["consent_granted"]
        and history_analysis["sufficient_history"]
        and history_analysis["sustained_decline"]
    ):
        obs = list(history_analysis["declining_signals"])
        obs.append(
            f"Observation completeness: {history_analysis['observation_completeness']:.0%} "
            f"({history_analysis['available_weeks_count']}/{history_analysis['total_weeks']} weeks)."
        )
        timestamps = [
            ts for ts in history_analysis.get("observed_week_dates", [])[-cfg.sustained_decline_weeks :] if ts
        ] + [c["timestamp"] for c in checkins if c.get("timestamp")]

        triggered.append(
            {
                "rule_id": "RULE_CONSENT_ENGAGEMENT_CHANGE",
                "reason": (
                    "Sustained multi-week decline observed in consent-based academic "
                    "engagement relative to the student's individual baseline."
                ),
                "supporting_observations": obs,
                "timestamps": timestamps,
                "suggested_next_action": (
                    "Offer a voluntary, non-punitive academic advising or peer tutoring "
                    "check-in after coordinator review; engagement changes alone do not "
                    "indicate underlying personal or clinical causes."
                ),
            }
        )

    return triggered
