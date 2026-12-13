"""Reusable chronological historical analysis utilities for synthetic academic engagement.

Calculates individual baselines, recent changes, observation completeness,
and sustained declines while explicitly handling missing observations,
temporary fluctuations/recovery, insufficient history, and consent status.
"""

from __future__ import annotations

from statistics import mean
from typing import Any


def _safe_mean(values: list[float | int | None]) -> float | None:
    """Compute mean ignoring None values; never treat missing observations as zero."""
    valid = [float(v) for v in values if v is not None]
    if not valid:
        return None
    return round(mean(valid), 3)


def analyze_engagement_history(
    student_data: dict[str, Any],
    min_weeks_observed: int = 4,
    sustained_weeks: int = 2,
    lms_drop_pct_threshold: float = 25.0,
    attendance_drop_threshold: float = 0.12,
    assignment_drop_threshold: float = 0.15,
) -> dict[str, Any]:
    """Analyze 8-week chronological engagement observations against an individual baseline.

    Args:
        student_data: Synthetic student dictionary.
        min_weeks_observed: Minimum valid observed weeks required to evaluate trends.
        sustained_weeks: Number of consecutive recent weeks required to classify a
            decline as sustained rather than a temporary fluctuation.
        lms_drop_pct_threshold: Percentage drop from individual LMS baseline.
        attendance_drop_threshold: Absolute drop from individual attendance baseline.
        assignment_drop_threshold: Absolute drop from individual assignment completion baseline.

    Returns:
        Structured historical analysis dictionary with explicit status, completeness,
        individual baselines, recent averages, and sustained-decline flags.
    """
    consent = bool(student_data.get("consent_engagement_tracking", False))
    if not consent:
        return {
            "status": "consent_unavailable",
            "consent_granted": False,
            "sufficient_history": False,
            "history_mode": "none",
            "total_weeks": 0,
            "available_weeks_count": 0,
            "observation_completeness": 0.0,
            "sustained_decline": False,
            "temporary_fluctuation_recovered": False,
            "declining_signals": [],
            "individual_baseline": {},
            "recent_window": {},
            "observed_week_dates": [],
            "uncertainty_notes": [
                "Student has not consented to academic engagement tracking; engagement metrics are excluded."
            ],
        }

    eng = student_data.get("engagement_history") or {}
    weekly = eng.get("weekly_observations")

    # Backward compatibility for legacy payloads lacking weekly_observations
    if not isinstance(weekly, list) or len(weekly) == 0:
        lms_curr = eng.get("lms_logins_current_week")
        lms_avg = eng.get("lms_logins_4wk_avg")
        att_curr = eng.get("attendance_rate_current")
        att_avg = eng.get("attendance_rate_4wk_avg")
        drop_pct = eng.get("engagement_drop_pct")

        if lms_curr is None and att_curr is None:
            return {
                "status": "insufficient_history",
                "consent_granted": True,
                "sufficient_history": False,
                "history_mode": "legacy_missing",
                "total_weeks": 0,
                "available_weeks_count": 0,
                "observation_completeness": 0.0,
                "sustained_decline": False,
                "temporary_fluctuation_recovered": False,
                "declining_signals": [],
                "individual_baseline": {},
                "recent_window": {},
                "observed_week_dates": [],
                "uncertainty_notes": ["No historical academic engagement observations available."],
            }

        signals: list[str] = []
        if drop_pct is not None and float(drop_pct) >= lms_drop_pct_threshold:
            signals.append(f"LMS activity {float(drop_pct):.1f}% below 4-week average")
        if att_curr is not None and att_avg is not None and (float(att_avg) - float(att_curr)) >= attendance_drop_threshold:
            signals.append(f"Attendance {float(att_avg) - float(att_curr):.0%} below 4-week average")

        return {
            "status": "legacy_scalar_evaluated",
            "consent_granted": True,
            "sufficient_history": True,
            "history_mode": "legacy_scalar_fallback",
            "total_weeks": 4,
            "available_weeks_count": 4,
            "observation_completeness": 1.0,
            "sustained_decline": len(signals) > 0,
            "temporary_fluctuation_recovered": False,
            "declining_signals": signals,
            "individual_baseline": {
                "lms_activity": lms_avg,
                "attendance_rate": att_avg,
            },
            "recent_window": {
                "lms_activity": lms_curr,
                "attendance_rate": att_curr,
            },
            "observed_week_dates": [],
            "uncertainty_notes": [
                "Evaluated from 4-week aggregate snapshot (multi-week series not provided)."
            ],
        }

    total_weeks = len(weekly)
    available = [
        w
        for w in weekly
        if w.get("observation_available", True) and w.get("consent_status", True)
    ]
    available_count = len(available)
    completeness = round(available_count / max(total_weeks, 1), 2)

    if available_count < min_weeks_observed:
        return {
            "status": "insufficient_history",
            "consent_granted": True,
            "sufficient_history": False,
            "history_mode": "weekly_series",
            "total_weeks": total_weeks,
            "available_weeks_count": available_count,
            "observation_completeness": completeness,
            "sustained_decline": False,
            "temporary_fluctuation_recovered": False,
            "declining_signals": [],
            "individual_baseline": {},
            "recent_window": {},
            "observed_week_dates": [w.get("week_date", "") for w in available if w.get("week_date")],
            "uncertainty_notes": [
                f"Only {available_count} of {total_weeks} weeks have available observations "
                f"(minimum {min_weeks_observed} required to establish an individual baseline)."
            ],
        }

    baseline_slice = available[:-sustained_weeks]
    recent_slice = available[-sustained_weeks:]

    base_lms = _safe_mean([w.get("lms_activity") for w in baseline_slice])
    base_att = _safe_mean([w.get("attendance_rate") for w in baseline_slice])
    base_assign = _safe_mean([w.get("assignment_completion_rate") for w in baseline_slice])
    base_perf = _safe_mean([w.get("academic_performance") for w in baseline_slice])

    rec_lms = _safe_mean([w.get("lms_activity") for w in recent_slice])
    rec_att = _safe_mean([w.get("attendance_rate") for w in recent_slice])
    rec_assign = _safe_mean([w.get("assignment_completion_rate") for w in recent_slice])
    rec_perf = _safe_mean([w.get("academic_performance") for w in recent_slice])

    declining_signals: list[str] = []
    fluctuation_recovered = False

    # Check consecutive sustained decline across ALL weeks in recent_slice
    if base_lms is not None and base_lms > 0:
        lms_vals = [w.get("lms_activity") for w in recent_slice]
        if all(v is not None for v in lms_vals):
            drops = [(base_lms - float(v)) / base_lms * 100.0 for v in lms_vals]
            if all(d >= lms_drop_pct_threshold for d in drops):
                avg_drop = round((base_lms - float(rec_lms)) / base_lms * 100.0, 1)
                declining_signals.append(
                    f"Sustained LMS activity decline over {sustained_weeks} consecutive weeks "
                    f"({rec_lms:.1f} vs individual baseline {base_lms:.1f} logins/wk, -{avg_drop:.1f}%)."
                )
            elif any(d >= lms_drop_pct_threshold for d in drops[:-1]) and drops[-1] < (lms_drop_pct_threshold * 0.6):
                fluctuation_recovered = True

    if base_att is not None:
        att_vals = [w.get("attendance_rate") for w in recent_slice]
        if all(v is not None for v in att_vals):
            att_drops = [base_att - float(v) for v in att_vals]
            if all(d >= attendance_drop_threshold for d in att_drops):
                declining_signals.append(
                    f"Sustained attendance decline over {sustained_weeks} consecutive weeks "
                    f"({rec_att:.0%} vs individual baseline {base_att:.0%})."
                )
            elif any(d >= attendance_drop_threshold for d in att_drops[:-1]) and att_drops[-1] < (attendance_drop_threshold * 0.6):
                fluctuation_recovered = True

    if base_assign is not None:
        assign_vals = [w.get("assignment_completion_rate") for w in recent_slice]
        if all(v is not None for v in assign_vals):
            assign_drops = [base_assign - float(v) for v in assign_vals]
            if all(d >= assignment_drop_threshold for d in assign_drops):
                declining_signals.append(
                    f"Sustained assignment completion decline over {sustained_weeks} consecutive weeks "
                    f"({rec_assign:.0%} vs individual baseline {base_assign:.0%})."
                )
            elif any(d >= assignment_drop_threshold for d in assign_drops[:-1]) and assign_drops[-1] < (assignment_drop_threshold * 0.6):
                fluctuation_recovered = True

    sustained_decline = len(declining_signals) > 0
    if sustained_decline:
        fluctuation_recovered = False

    uncertainty_notes: list[str] = []
    if completeness < 1.0:
        uncertainty_notes.append(
            f"Observation completeness is {completeness:.0%} ({available_count}/{total_weeks} weeks available); "
            "missing weeks were excluded rather than treated as zero engagement."
        )
    if sustained_decline:
        uncertainty_notes.append(
            "Academic engagement changes alone do not indicate why a decline occurred "
            "(e.g., offline study, schedule changes, or temporary personal factors are possible)."
        )
    elif fluctuation_recovered:
        uncertainty_notes.append(
            "A temporary single-week dip was observed earlier in the window, followed by recovery in the latest week."
        )

    return {
        "status": (
            "sustained_decline_detected"
            if sustained_decline
            else ("temporary_fluctuation_recovered" if fluctuation_recovered else "stable")
        ),
        "consent_granted": True,
        "sufficient_history": True,
        "history_mode": "weekly_series",
        "total_weeks": total_weeks,
        "available_weeks_count": available_count,
        "observation_completeness": completeness,
        "sustained_decline": sustained_decline,
        "temporary_fluctuation_recovered": fluctuation_recovered,
        "declining_signals": declining_signals,
        "individual_baseline": {
            "lms_activity": base_lms,
            "attendance_rate": base_att,
            "assignment_completion_rate": base_assign,
            "academic_performance": base_perf,
        },
        "recent_window": {
            "lms_activity": rec_lms,
            "attendance_rate": rec_att,
            "assignment_completion_rate": rec_assign,
            "academic_performance": rec_perf,
        },
        "observed_week_dates": [w.get("week_date", "") for w in available if w.get("week_date")],
        "uncertainty_notes": uncertainty_notes,
    }
