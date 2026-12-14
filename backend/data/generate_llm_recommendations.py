"""Controlled NVIDIA Nemotron + FAISS RAG recommendation generation utility.

Upgrades eligible synthetic pending alerts (demo_session_id IS NULL) that currently
hold deterministic/seeded recommendations and have not been modified or reviewed
by a coordinator.

Safeguards:
- Defaults to read-only --dry-run mode (makes zero DB writes and zero LLM API calls).
- Excludes reviewed, approved, dismissed, superseded, historical, already-LLM, and
  coordinator-modified alerts.
- Strips student names, student_ids, alert codes, and request/check-in IDs before
  calling NVIDIA Nemotron, and enforces student engagement consent.
- Validates every LLM output for resource grounding, allowed departments,
  engagement-only academic focus, and absence of clinical/diagnostic language.
- Preserves original recommendations in ActivityLog on success; preserves existing
  deterministic recommendations on failure or validation rejection.
- Never creates ServiceNow tasks or modifies rules, priorities, or student records.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.database import SessionLocal
from backend.integrations.nvidia.nemotron_client import generate_grounded_recommendation
from backend.ml.recommendation_safeguards import (
    ACADEMIC_ENGAGEMENT_DEPARTMENTS,
    VALID_SUPPORT_DEPARTMENTS,
    scrub_student_identifiers,
    validate_recommendation_safeguards,
)
from backend.ml.rule_engine import evaluate_rules
from backend.models import EarlyWarningAlert, Student
from backend.rag.retriever import _build_query_from_observations, retrieve_support_resources
from backend.services.ai_orchestrator import student_orm_to_dict
from backend.services.serializers import record_activity

DETERMINISTIC_ELIGIBLE_MODES = frozenset(
    {
        "refined_rule_seed",
        "refined_rule_refresh",
        "deterministic_seed",
        "deterministic_fallback",
        "no_resource_fallback",
        "missing_api_key",
        "fallback_due_to_validation",
    }
)


def _is_eligible_mode(mode: str | None) -> bool:
    clean = (mode or "").strip()
    if clean in DETERMINISTIC_ELIGIBLE_MODES:
        return True
    return clean.startswith("fallback_due_to_error:")


def check_alert_eligibility(alert: EarlyWarningAlert) -> tuple[bool, str | None]:
    """Return (True, None) if alert is eligible for controlled LLM generation."""
    if alert.demo_session_id is not None:
        return False, "demo_session_scoped"
    if alert.student is None or not alert.student.is_synthetic:
        return False, "non_synthetic_record"
    if alert.human_review_status != "pending_coordinator_review":
        return False, f"non_pending_status:{alert.human_review_status}"
    if alert.reviewed_at is not None:
        return False, "already_reviewed"
    if alert.support_action is not None:
        return False, "has_support_action"
    if alert.ai_inference_mode == "historical_seed":
        return False, "historical_record"
    if alert.recommendation is None:
        return False, "missing_recommendation"
    if alert.recommendation.modified_by_coordinator:
        return False, "modified_by_coordinator"
    if alert.ai_inference_mode == "nvidia_nim" and alert.recommendation.llm_mode == "nvidia_nim":
        return False, "already_nvidia_nim"
    if not (
        _is_eligible_mode(alert.ai_inference_mode)
        and _is_eligible_mode(alert.recommendation.llm_mode)
    ):
        return (
            False,
            f"ineligible_mode:{alert.ai_inference_mode}/{alert.recommendation.llm_mode}",
        )
    return True, None


def _scrub_identifiers(text: str, student: Student) -> str:
    """Redact student names, student_id, request/check-in IDs, and alert codes."""
    return scrub_student_identifiers(
        str(text or ""),
        student_id=student.student_id,
        student_name=student.name,
    )


def build_anonymized_observations(
    alert: EarlyWarningAlert,
    student_dict: dict[str, Any],
    valid_rules: list[dict[str, Any]],
) -> dict[str, Any]:
    """Construct PII-free, consent-enforced observations for RAG & NVIDIA Nemotron."""
    student = alert.student
    consent_granted = bool(student.consent_engagement_tracking)

    permitted_rules = [
        r
        for r in valid_rules
        if consent_granted or r.get("rule_id") != "RULE_CONSENT_ENGAGEMENT_CHANGE"
    ]
    supporting_observations: list[str] = []
    for r in permitted_rules:
        for obs in r.get("supporting_observations") or []:
            scrubbed = _scrub_identifiers(str(obs), student)
            if scrubbed:
                supporting_observations.append(scrubbed)

    reported = alert.student_reported_facts or {}
    latest_feedback = _scrub_identifiers(
        str(reported.get("latest_feedback_text") or ""),
        student,
    )
    difficulties = [
        _scrub_identifiers(str(d), student)
        for d in (reported.get("self_reported_academic_difficulties") or [])
        if d
    ]
    requested_assistance = [
        _scrub_identifiers(str(a), student)
        for a in (reported.get("requested_assistance_types") or [])
        if a
    ]

    rule_ids = sorted({str(r.get("rule_id") or "") for r in permitted_rules if r.get("rule_id")})
    payload: dict[str, Any] = {
        "academic_department": student.department,
        "year_of_study": student.year_of_study,
        "consent_engagement_tracking": consent_granted,
        "engagement_only_observation": (
            rule_ids == ["RULE_CONSENT_ENGAGEMENT_CHANGE"]
            and not latest_feedback
            and not difficulties
            and not requested_assistance
        ),
        "triggered_rule_types": rule_ids,
        "feedback_text": latest_feedback,
        "self_reported_academic_difficulties": difficulties,
        "requested_assistance": requested_assistance,
        "supporting_observations": supporting_observations,
    }
    if consent_granted and "RULE_CONSENT_ENGAGEMENT_CHANGE" in rule_ids:
        payload["engagement_note"] = (
            "Sustained multi-week decline in consented academic engagement relative to individual baseline. "
            "Offer clear, voluntary academic advising or peer tutoring; engagement changes alone do not imply clinical causes."
        )

    # Assert zero student identifiers remain anywhere in the outbound JSON
    serialized = json.dumps(payload, default=str)
    if student.student_id and student.student_id.lower() in serialized.lower():
        raise ValueError("Outbound payload failed PII check: student_id detected.")
    if student.name and student.name.lower() in serialized.lower():
        raise ValueError("Outbound payload failed PII check: student name detected.")
    return payload


def validate_llm_recommendation(
    rec_result: dict[str, Any],
    observations: dict[str, Any],
    retrieved_resources: list[dict[str, Any]],
) -> tuple[bool, list[str]]:
    """Strictly validate NVIDIA Nemotron recommendation against evidence and safeguards."""
    return validate_recommendation_safeguards(rec_result, observations, retrieved_resources)


def _retrieve_grounded_resources_for_observations(
    observations: dict[str, Any],
    top_k: int = 3,
) -> list[dict[str, Any]]:
    query = _build_query_from_observations(observations)
    if observations.get("engagement_only_observation"):
        candidates = retrieve_support_resources(query, top_k=5)
        academic_only = [
            r for r in candidates if r.get("department") in ACADEMIC_ENGAGEMENT_DEPARTMENTS
        ]
        return (academic_only or candidates)[:top_k]
    return retrieve_support_resources(query, top_k=top_k)


def generate_llm_recommendations(
    db: Session,
    *,
    dry_run: bool = True,
    diagnose: bool = False,
    limit: int | None = None,
    alert_id: str | None = None,
    sleep_between_calls_s: float = 0.25,
) -> dict[str, Any]:
    """Inspect eligible pending alerts and optionally generate or diagnose Nemotron recommendations.

    In dry_run mode, performs zero DB writes and zero external LLM calls.
    In diagnose mode, performs genuine NVIDIA inference and full validation without DB writes.
    """
    stmt = (
        select(EarlyWarningAlert)
        .options(
            joinedload(EarlyWarningAlert.student).joinedload(Student.observations),
            joinedload(EarlyWarningAlert.student).joinedload(Student.support_requests),
            joinedload(EarlyWarningAlert.recommendation),
            joinedload(EarlyWarningAlert.support_action),
        )
        .order_by(EarlyWarningAlert.created_at.asc())
    )
    if alert_id:
        clean_id = alert_id.strip()
        stmt = stmt.where(
            (EarlyWarningAlert.id == clean_id) | (EarlyWarningAlert.alert_code == clean_id)
        )
    else:
        stmt = stmt.where(EarlyWarningAlert.demo_session_id.is_(None))

    all_alerts = db.execute(stmt).unique().scalars().all()

    eligible_alerts: list[EarlyWarningAlert] = []
    skipped_alerts: list[dict[str, Any]] = []

    for alert in all_alerts:
        ok, reason = check_alert_eligibility(alert)
        if not ok:
            skipped_alerts.append(
                {
                    "alert_id": alert.id,
                    "alert_code": alert.alert_code,
                    "status": alert.human_review_status,
                    "ai_inference_mode": alert.ai_inference_mode,
                    "reason": reason,
                }
            )
            continue
        eligible_alerts.append(alert)

    if limit is not None and limit >= 0:
        over_limit = eligible_alerts[limit:]
        for alert in over_limit:
            skipped_alerts.append(
                {
                    "alert_id": alert.id,
                    "alert_code": alert.alert_code,
                    "status": alert.human_review_status,
                    "ai_inference_mode": alert.ai_inference_mode,
                    "reason": "excluded_by_limit",
                }
            )
        eligible_alerts = eligible_alerts[:limit]

    proposed_changes: list[dict[str, Any]] = []
    updated_alerts: list[dict[str, Any]] = []
    failed_alerts: list[dict[str, Any]] = []
    diagnostic_reports: list[dict[str, Any]] = []

    for idx, alert in enumerate(eligible_alerts):
        student_dict = student_orm_to_dict(alert.student)
        # Use alert's stored valid rules if present, otherwise evaluate rules for read-only retrieval
        valid_rules = list(alert.triggered_rules or []) or evaluate_rules(student_dict)
        observations = build_anonymized_observations(alert, student_dict, valid_rules)
        retrieved = _retrieve_grounded_resources_for_observations(observations, top_k=3)
        retrieved_ids = [r["resource_id"] for r in retrieved if r.get("resource_id")]

        if dry_run and not diagnose:
            proposed_changes.append(
                {
                    "alert_id": alert.id,
                    "alert_code": alert.alert_code,
                    "department": alert.student.department,
                    "current_ai_inference_mode": alert.ai_inference_mode,
                    "current_llm_mode": alert.recommendation.llm_mode,
                    "target_llm_mode": "nvidia_nim",
                    "consent_engagement_tracking": bool(alert.student.consent_engagement_tracking),
                    "engagement_only_observation": observations["engagement_only_observation"],
                    "retrieved_resource_ids": retrieved_ids,
                }
            )
            continue

        if not diagnose:
            # Re-check pending status and coordinator modification right before external LLM call & write
            db.refresh(alert)
            if alert.recommendation is not None:
                db.refresh(alert.recommendation)
            still_ok, skip_reason = check_alert_eligibility(alert)
            if not still_ok:
                skipped_alerts.append(
                    {
                        "alert_id": alert.id,
                        "alert_code": alert.alert_code,
                        "status": alert.human_review_status,
                        "ai_inference_mode": alert.ai_inference_mode,
                        "reason": f"recheck_skipped:{skip_reason}",
                    }
                )
                continue

        if idx > 0 and sleep_between_calls_s > 0:
            time.sleep(sleep_between_calls_s)

        try:
            if diagnose:
                rec_result = generate_grounded_recommendation(
                    observations,
                    retrieved,
                    include_diagnostics=True,
                )
            else:
                rec_result = generate_grounded_recommendation(observations, retrieved)
            rec_result["retrieved_resources"] = retrieved
        except Exception as exc:
            failed_alerts.append(
                {
                    "alert_id": alert.id,
                    "alert_code": alert.alert_code,
                    "stage": "llm_inference",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            continue

        used_resources = rec_result.get("retrieved_resources") or retrieved
        is_valid, validation_errors = validate_llm_recommendation(
            rec_result, observations, used_resources
        )
        nemotron_validation_errors = rec_result.get("validation_errors") or []

        if diagnose:
            diag_entry: dict[str, Any] = {
                "alert_id": alert.id,
                "alert_code": alert.alert_code,
                "department": alert.student.department,
                "consent_engagement_tracking": bool(alert.student.consent_engagement_tracking),
                "engagement_only_observation": observations["engagement_only_observation"],
                "retrieved_resources": [
                    {
                        "resource_id": r.get("resource_id"),
                        "title": r.get("title"),
                        "department": r.get("department"),
                        "similarity_score": r.get("similarity_score"),
                    }
                    for r in retrieved
                ],
                "llm_mode_returned": rec_result.get("llm_mode"),
                "nemotron_validation_errors": nemotron_validation_errors,
                "utility_validation_passed": is_valid,
                "utility_validation_errors": validation_errors,
                "llm_diagnostics": rec_result.get("llm_diagnostics"),
                "normalized_output_preview": {
                    "suggested_department": rec_result.get("suggested_department"),
                    "recommended_support_action": rec_result.get("recommended_support_action"),
                    "reason_for_recommendation": rec_result.get("reason_for_recommendation"),
                    "supporting_resource_references": rec_result.get("supporting_resource_references"),
                    "relevant_limitations": rec_result.get("relevant_limitations"),
                },
                "db_persisted": False,
            }
            diagnostic_reports.append(diag_entry)
            if not is_valid:
                failed_alerts.append(
                    {
                        "alert_id": alert.id,
                        "alert_code": alert.alert_code,
                        "stage": "validation",
                        "llm_mode_returned": rec_result.get("llm_mode"),
                        "nemotron_validation_errors": nemotron_validation_errors,
                        "errors": validation_errors,
                    }
                )
            continue

        if not is_valid:
            failed_alerts.append(
                {
                    "alert_id": alert.id,
                    "alert_code": alert.alert_code,
                    "stage": "validation",
                    "llm_mode_returned": rec_result.get("llm_mode"),
                    "nemotron_validation_errors": nemotron_validation_errors,
                    "errors": validation_errors,
                }
            )
            continue

        # Final recheck immediately before persisting DB changes
        db.refresh(alert)
        db.refresh(alert.recommendation)
        still_ok, skip_reason = check_alert_eligibility(alert)
        if not still_ok:
            skipped_alerts.append(
                {
                    "alert_id": alert.id,
                    "alert_code": alert.alert_code,
                    "status": alert.human_review_status,
                    "ai_inference_mode": alert.ai_inference_mode,
                    "reason": f"pre_commit_skipped:{skip_reason}",
                }
            )
            continue

        rec = alert.recommendation
        previous_snapshot = {
            "recommended_support_action": rec.recommended_support_action,
            "suggested_department": rec.suggested_department,
            "reason_for_recommendation": rec.reason_for_recommendation,
            "supporting_resource_references": rec.supporting_resource_references or [],
            "relevant_limitations": rec.relevant_limitations,
            "previous_llm_mode": rec.llm_mode,
            "previous_ai_inference_mode": alert.ai_inference_mode,
        }

        generated_at = datetime.now(timezone.utc)
        model_name = str(rec_result.get("model_name") or "").strip() or None
        selected_refs = rec_result["supporting_resource_references"]
        selected_ids = [r["resource_id"] for r in selected_refs if isinstance(r, dict) and r.get("resource_id")]
        all_retrieved_ids = [r["resource_id"] for r in used_resources if r.get("resource_id")]

        rec.recommended_support_action = str(rec_result["recommended_support_action"]).strip()
        rec.suggested_department = str(rec_result["suggested_department"]).strip()
        rec.reason_for_recommendation = str(rec_result["reason_for_recommendation"]).strip()
        rec.supporting_resource_references = selected_refs
        rec.relevant_limitations = str(rec_result["relevant_limitations"]).strip()
        rec.llm_mode = "nvidia_nim"
        rec.updated_at = generated_at

        alert.ai_inference_mode = "nvidia_nim"
        sources = list(alert.information_sources or [])
        if "University Knowledge Base (FAISS RAG)" not in sources:
            sources.append("University Knowledge Base (FAISS RAG)")
        if "NVIDIA NIM Nemotron" not in sources:
            sources.append("NVIDIA NIM Nemotron")
        alert.information_sources = sources

        record_activity(
            db,
            entity_type="recommendation",
            entity_id=alert.alert_code,
            action="recommendation_llm_generated",
            actor="llm_recommendation_utility",
            details={
                "model_name": model_name,
                "generated_at": generated_at.isoformat(),
                "llm_mode": "nvidia_nim",
                "retrieved_resource_ids": all_retrieved_ids,
                "selected_resource_ids": selected_ids,
                "previous_recommendation": previous_snapshot,
            },
            demo_session_id=None,
        )
        db.commit()

        updated_alerts.append(
            {
                "alert_id": alert.id,
                "alert_code": alert.alert_code,
                "model_name": model_name,
                "generated_at": generated_at.isoformat(),
                "suggested_department": rec.suggested_department,
                "selected_resource_ids": selected_ids,
            }
        )

    result: dict[str, Any] = {
        "dry_run": dry_run and not diagnose,
        "diagnose": diagnose,
        "inspected_alerts": len(all_alerts),
        "eligible_count": len(eligible_alerts),
        "skipped_count": len(skipped_alerts),
        "expected_nvidia_api_calls": len(eligible_alerts),
        "updated_count": len(updated_alerts),
        "failed_count": len(failed_alerts),
        "servicenow_tasks_created": 0,
        "eligible_alerts": [
            {"alert_id": a.id, "alert_code": a.alert_code} for a in eligible_alerts
        ],
        "skipped_alerts": skipped_alerts,
        "proposed_changes": proposed_changes,
        "updated_alerts": updated_alerts,
        "failed_alerts": failed_alerts,
    }
    if diagnose:
        result["diagnostic_reports"] = diagnostic_reports
    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Controlled NVIDIA Nemotron + FAISS RAG recommendation generator."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run read-only audit without DB modifications or external LLM calls (default).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute live NVIDIA Nemotron + FAISS RAG generation and persist validated updates.",
    )
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="Execute live NVIDIA Nemotron inference and validation diagnostics without persisting DB writes.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of eligible pending alerts to process.",
    )
    parser.add_argument(
        "--alert-id",
        type=str,
        default=None,
        help="Target a specific alert by UUID or alert_code (still checks eligibility).",
    )
    args = parser.parse_args()

    if sum(bool(flag) for flag in (args.dry_run, args.apply, args.diagnose)) > 1:
        raise SystemExit("Pass only one of --dry-run, --apply, or --diagnose.")

    dry_run = not args.apply
    with SessionLocal() as db:
        report = generate_llm_recommendations(
            db,
            dry_run=dry_run,
            diagnose=bool(args.diagnose),
            limit=args.limit,
            alert_id=args.alert_id,
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
