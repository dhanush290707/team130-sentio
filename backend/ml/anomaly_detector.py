"""Isolation Forest operational anomaly detection demonstration module.

IMPORTANT: This module demonstrates unsupervised anomaly detection on synthetic
operational and consent-based engagement features only. An anomaly signal alone
must NEVER generate a student-level wellbeing judgment, psychological risk score,
or initiate support actions.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from backend.data.synthetic_generator import generate_synthetic_dataset

FEATURE_COLUMNS = [
    "total_requests_30d",
    "unresolved_requests_count",
    "max_days_waiting",
    "engagement_drop_pct",
    "attendance_rate_current",
    "previous_support_interactions",
]

ARTIFACT_PATH = Path(__file__).resolve().parent / "artifacts" / "isolation_forest.joblib"

_MODEL_BUNDLE: dict[str, Any] | None = None


def extract_features(student_data: dict[str, Any]) -> dict[str, float]:
    """Extract numeric operational and consent-based engagement features."""
    support_requests = student_data.get("support_requests") or []
    unresolved = [
        r for r in support_requests if r.get("status") in {"open", "in_progress"}
    ]
    max_wait = max((int(r.get("days_waiting", 0)) for r in unresolved), default=0)

    consent = bool(student_data.get("consent_engagement_tracking"))
    eng = student_data.get("engagement_history") or {}
    drop_pct = float(eng.get("engagement_drop_pct") or 0.0) if consent else 0.0
    att_curr = (
        float(eng.get("attendance_rate_current"))
        if consent and eng.get("attendance_rate_current") is not None
        else 0.85
    )

    return {
        "total_requests_30d": float(len(support_requests)),
        "unresolved_requests_count": float(len(unresolved)),
        "max_days_waiting": float(max_wait),
        "engagement_drop_pct": drop_pct,
        "attendance_rate_current": att_curr,
        "previous_support_interactions": float(
            student_data.get("previous_support_interactions") or 0
        ),
    }


def _students_to_dataframe(students: list[dict[str, Any]]) -> pd.DataFrame:
    rows = [extract_features(s) for s in students]
    return pd.DataFrame(rows, columns=FEATURE_COLUMNS)


def train_isolation_forest(
    students: list[dict[str, Any]] | None = None,
    contamination: float = 0.25,
    seed: int = 42,
    save_artifact: bool = True,
) -> dict[str, Any]:
    """Train and optionally persist the Isolation Forest demonstration model."""
    global _MODEL_BUNDLE

    if students is None:
        dataset = generate_synthetic_dataset(num_students=60, seed=seed, save_to_disk=False)
        students = dataset["students"]

    df = _students_to_dataframe(students)
    scaler = StandardScaler()
    x_scaled = scaler.fit_transform(df[FEATURE_COLUMNS])

    model = IsolationForest(
        n_estimators=100,
        contamination=contamination,
        random_state=seed,
    )
    model.fit(x_scaled)

    bundle = {
        "model": model,
        "scaler": scaler,
        "feature_columns": FEATURE_COLUMNS,
        "seed": seed,
        "training_samples": len(df),
    }

    if save_artifact:
        ARTIFACT_PATH.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(bundle, ARTIFACT_PATH)

    _MODEL_BUNDLE = bundle
    return bundle


def _get_model_bundle() -> dict[str, Any]:
    """Lazy-load persisted Isolation Forest bundle, or train once if absent."""
    global _MODEL_BUNDLE
    if _MODEL_BUNDLE is not None:
        return _MODEL_BUNDLE
    if ARTIFACT_PATH.exists():
        _MODEL_BUNDLE = joblib.load(ARTIFACT_PATH)
        return _MODEL_BUNDLE
    return train_isolation_forest(save_artifact=True)


def detect_operational_anomaly(student_data: dict[str, Any]) -> dict[str, Any]:
    """Run Isolation Forest anomaly detection on a single student's operational features.

    Returns operational anomaly status separately from rule-based early warnings.
    """
    bundle = _get_model_bundle()
    features = extract_features(student_data)
    df = pd.DataFrame([features], columns=FEATURE_COLUMNS)
    x_scaled = bundle["scaler"].transform(df)

    pred = int(bundle["model"].predict(x_scaled)[0])  # -1 = anomaly, 1 = normal
    raw_score = float(bundle["model"].decision_function(x_scaled)[0])
    is_anomaly = pred == -1

    return {
        "model_name": "IsolationForest",
        "is_operational_anomaly": is_anomaly,
        "anomaly_score": round(raw_score, 4),
        "features_evaluated": features,
        "interpretation": (
            "Operational/engagement pattern differs from synthetic cohort baseline."
            if is_anomaly
            else "Operational/engagement pattern is within synthetic cohort baseline."
        ),
        "disclaimer": (
            "ML anomaly detection is an operational demonstration signal only. "
            "It does not diagnose wellbeing, assign psychological risk scores, "
            "or initiate support actions."
        ),
    }


def evaluate_isolation_forest(seed: int = 42) -> dict[str, Any]:
    """Run reproducible evaluation of Isolation Forest on a synthetic test cohort."""
    bundle = train_isolation_forest(seed=seed, save_artifact=True)
    eval_data = generate_synthetic_dataset(num_students=50, seed=seed + 1, save_to_disk=False)
    students = eval_data["students"]

    df = _students_to_dataframe(students)
    x_scaled = bundle["scaler"].transform(df[FEATURE_COLUMNS])
    preds = bundle["model"].predict(x_scaled)

    total = len(students)
    flagged_total = int(np.sum(preds == -1))
    emerging_indices = [
        i for i, s in enumerate(students) if s["scenario_category"] == "emerging_support_need"
    ]
    normal_indices = [
        i for i, s in enumerate(students) if s["scenario_category"] == "normal"
    ]

    emerging_flagged = (
        int(np.sum(preds[emerging_indices] == -1)) if emerging_indices else 0
    )
    normal_flagged = int(np.sum(preds[normal_indices] == -1)) if normal_indices else 0

    return {
        "seed": seed,
        "evaluation_samples": total,
        "total_anomalies_flagged": flagged_total,
        "emerging_cohort_count": len(emerging_indices),
        "emerging_cohort_flagged": emerging_flagged,
        "normal_cohort_count": len(normal_indices),
        "normal_cohort_flagged": normal_flagged,
        "note": (
            "Unsupervised operational anomaly separation on synthetic data; "
            "not a clinical accuracy metric."
        ),
    }
