"""Hybrid early warning ML & rule-based detection package for Sentio."""

from __future__ import annotations

from typing import Any

from backend.ml.anomaly_detector import (
    detect_operational_anomaly,
    evaluate_isolation_forest,
    train_isolation_forest,
)
from backend.ml.rule_engine import RuleConfig, evaluate_rules


def detect_early_warnings(
    student_data: dict[str, Any],
    rule_config: RuleConfig | None = None,
) -> dict[str, Any]:
    """Run hybrid early-warning detection (transparent rules + separate ML demo).

    Args:
        student_data: Student dictionary matching the synthetic data schema.
        rule_config: Optional RuleConfig for threshold customization.

    Returns:
        JSON-compatible dictionary with triggered rules, early_warning_flagged bool,
        and separate ml_demonstration output.
    """
    if not isinstance(student_data, dict):
        raise ValueError("student_data must be a dictionary.")

    triggered_rules = evaluate_rules(student_data, config=rule_config)
    ml_result = detect_operational_anomaly(student_data)

    # Primary basis for early warnings is transparent, actionable rule observations.
    # ML anomaly alone never triggers an alert or judgment.
    return {
        "student_id": student_data.get("student_id", "UNKNOWN"),
        "early_warning_flagged": len(triggered_rules) > 0,
        "triggered_rules_count": len(triggered_rules),
        "triggered_rules": triggered_rules,
        "ml_demonstration": ml_result,
    }


__all__ = [
    "RuleConfig",
    "detect_early_warnings",
    "detect_operational_anomaly",
    "evaluate_isolation_forest",
    "evaluate_rules",
    "generate_explainable_alert",
    "run_demo_scenario",
    "train_isolation_forest",
]


def __getattr__(name: str):
    if name in {"generate_explainable_alert", "run_demo_scenario"}:
        from backend.ml import explainable_engine

        return getattr(explainable_engine, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
