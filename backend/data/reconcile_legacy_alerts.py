"""Safe, idempotent reconciliation utility for legacy pending alerts in Sentio.

Revalidates pending alerts (demo_session_id IS NULL) against actual stored
student records using the current detection engine. Supports:
- --action refresh (recommended): recomputes evidence/summary/priority/recommendation
  using only currently valid rules while preserving original evidence in audit history
  and keeping pending status; supersedes only if zero valid rules remain.
- --action dismiss: dismisses alerts whose rules no longer match.
- --action supersede: supersedes alerts ONLY when zero valid rules remain.

Never modifies reviewed alerts or existing support actions.
Never creates ServiceNow tasks.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.data.update_synthetic_dataset import (
    _compute_priority,
    _select_recommendation_for_student,
)
from backend.database import SessionLocal
from backend.ml import detect_early_warnings
from backend.models import EarlyWarningAlert, Recommendation, Student
from backend.services.ai_orchestrator import student_orm_to_dict
from backend.services.serializers import record_activity

ReconcileAction = Literal["dismiss", "supersede", "refresh"]

_DEFAULT_REASON = (
    "Reconciled by legacy alert validation utility against actual stored student "
    "observations and refined 8-week detection rules. Original evidence preserved in audit history."
)


def reconcile_legacy_pending_alerts(
    db: Session,
    action: ReconcileAction = "refresh",
    reason: str = _DEFAULT_REASON,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Revalidate pending alerts and optionally refresh, dismiss, or supersede them.

    In dry_run=True, executes strictly read-only SELECTs with zero DB mutations.
    """
    if action not in {"dismiss", "supersede", "refresh"}:
        raise ValueError("action must be 'dismiss', 'supersede', or 'refresh'.")

    pending_alerts = db.execute(
        select(EarlyWarningAlert)
        .options(
            joinedload(EarlyWarningAlert.student).joinedload(Student.observations),
            joinedload(EarlyWarningAlert.student).joinedload(Student.support_requests),
            joinedload(EarlyWarningAlert.recommendation),
            joinedload(EarlyWarningAlert.support_action),
        )
        .where(
            EarlyWarningAlert.demo_session_id.is_(None),
            EarlyWarningAlert.human_review_status == "pending_coordinator_review",
        )
        .order_by(EarlyWarningAlert.created_at.asc())
    ).unique().scalars().all()

    total_reviewed_or_other = db.execute(
        select(EarlyWarningAlert).where(
            EarlyWarningAlert.demo_session_id.is_(None),
            EarlyWarningAlert.human_review_status != "pending_coordinator_review",
        )
    ).scalars().all()

    candidates: list[dict[str, Any]] = []
    skipped_valid_for_supersede: list[dict[str, Any]] = []
    valid_pending_count = 0
    refreshed_count = 0
    superseded_count = 0
    dismissed_count = 0

    def _run(commit_changes: bool) -> None:
        nonlocal valid_pending_count, refreshed_count, superseded_count, dismissed_count
        now_utc = datetime.now(timezone.utc)

        for alert in pending_alerts:
            if alert.support_action is not None:
                valid_pending_count += 1
                continue

            student_dict = student_orm_to_dict(alert.student)
            recomputed = detect_early_warnings(student_dict)
            valid_rules = recomputed["triggered_rules"]
            existing_rule_ids = sorted(
                {r.get("rule_id", "") for r in (alert.triggered_rules or []) if r.get("rule_id")}
            )
            recomputed_rule_ids = sorted(
                {r.get("rule_id", "") for r in valid_rules if r.get("rule_id")}
            )

            rules_changed = existing_rule_ids != recomputed_rule_ids
            has_valid_rules = len(valid_rules) > 0

            if not rules_changed and has_valid_rules:
                valid_pending_count += 1
                continue

            # Supersede is allowed ONLY when no valid triggering rules remain
            if action == "supersede" and has_valid_rules:
                skipped_valid_for_supersede.append(
                    {
                        "alert_code": alert.alert_code,
                        "student_id": alert.student.student_id,
                        "existing_rules": existing_rule_ids,
                        "recomputed_rules": recomputed_rule_ids,
                        "reason": "Skipped supersede because valid triggering rules still remain.",
                    }
                )
                valid_pending_count += 1
                continue

            if action == "refresh":
                outcome_status = "pending_coordinator_review" if has_valid_rules else "superseded"
            elif action == "supersede":
                outcome_status = "superseded"
            else:
                outcome_status = "dismissed"

            new_priority = (
                _compute_priority(student_dict, valid_rules) if has_valid_rules else alert.operational_priority
            )
            new_rec_data = (
                _select_recommendation_for_student(student_dict, valid_rules)
                if has_valid_rules
                else None
            )

            candidates.append(
                {
                    "alert_id": alert.id,
                    "alert_code": alert.alert_code,
                    "student_id": alert.student.student_id,
                    "ai_inference_mode": alert.ai_inference_mode,
                    "existing_rules": existing_rule_ids,
                    "recomputed_rules": recomputed_rule_ids,
                    "outcome_status": outcome_status,
                    "previous_priority": alert.operational_priority,
                    "recomputed_priority": new_priority,
                    "recomputed_department": (
                        new_rec_data["suggested_department"] if new_rec_data else None
                    ),
                }
            )

            if not commit_changes:
                continue

            # Snapshot original evidence before any modification
            original_snapshot = {
                "previous_status": alert.human_review_status,
                "original_rules": alert.triggered_rules or [],
                "original_supporting_observations": alert.supporting_observations or [],
                "original_summary": alert.concise_summary,
                "original_priority": alert.operational_priority,
                "original_recommendation": (
                    {
                        "recommended_support_action": alert.recommendation.recommended_support_action,
                        "suggested_department": alert.recommendation.suggested_department,
                        "reason_for_recommendation": alert.recommendation.reason_for_recommendation,
                    }
                    if alert.recommendation is not None
                    else None
                ),
            }

            existing_notes = (alert.coordinator_notes or "").strip()

            if action == "refresh" and has_valid_rules:
                alert.triggered_rules = valid_rules
                alert.supporting_observations = [
                    obs for r in valid_rules for obs in r.get("supporting_observations", [])
                ]
                alert.concise_summary = "; ".join(r["reason"] for r in valid_rules[:2])
                alert.operational_priority = new_priority
                alert.ml_demonstration_results = recomputed["ml_demonstration"]
                alert.ai_inference_mode = "refined_rule_refresh"

                sources = ["Support Request History"]
                if student_dict.get("voluntary_checkins"):
                    sources.append("Voluntary Student Check-Ins")
                if "RULE_CONSENT_ENGAGEMENT_CHANGE" in recomputed_rule_ids:
                    sources.append("Consent-Based Academic Engagement")
                sources.append("University Knowledge Base (FAISS RAG)")
                alert.information_sources = sources

                if new_rec_data is not None:
                    if alert.recommendation is None:
                        db.add(
                            Recommendation(
                                alert_id=alert.id,
                                demo_session_id=None,
                                recommended_support_action=new_rec_data["recommended_support_action"],
                                suggested_department=new_rec_data["suggested_department"],
                                reason_for_recommendation=new_rec_data["reason_for_recommendation"],
                                supporting_resource_references=new_rec_data["supporting_resource_references"],
                                relevant_limitations=new_rec_data["relevant_limitations"],
                                llm_mode="refined_rule_refresh",
                                modified_by_coordinator=False,
                            )
                        )
                    elif not alert.recommendation.modified_by_coordinator:
                        rec = alert.recommendation
                        rec.recommended_support_action = new_rec_data["recommended_support_action"]
                        rec.suggested_department = new_rec_data["suggested_department"]
                        rec.reason_for_recommendation = new_rec_data["reason_for_recommendation"]
                        rec.supporting_resource_references = new_rec_data["supporting_resource_references"]
                        rec.relevant_limitations = new_rec_data["relevant_limitations"]
                        rec.llm_mode = "refined_rule_refresh"

                note_entry = (
                    f"[Refreshed evidence] Removed outdated rule(s) "
                    f"{sorted(set(existing_rule_ids) - set(recomputed_rule_ids))}; "
                    f"retained valid rules {recomputed_rule_ids}."
                )
                alert.coordinator_notes = (
                    f"{existing_notes}\n{note_entry}".strip() if existing_notes else note_entry
                )
                alert.human_review_status = "pending_coordinator_review"

                record_activity(
                    db,
                    entity_type="alert",
                    entity_id=alert.alert_code,
                    action="legacy_alert_refreshed",
                    actor="reconciliation_utility",
                    details={
                        **original_snapshot,
                        "recomputed_rules": recomputed_rule_ids,
                        "new_priority": new_priority,
                        "reason": reason.strip(),
                    },
                    demo_session_id=None,
                )
                refreshed_count += 1
            else:
                note_entry = f"[Reconciled -> {outcome_status}] {reason.strip()}"
                alert.coordinator_notes = (
                    f"{existing_notes}\n{note_entry}".strip() if existing_notes else note_entry
                )
                alert.human_review_status = outcome_status
                alert.reviewed_at = now_utc

                record_activity(
                    db,
                    entity_type="alert",
                    entity_id=alert.alert_code,
                    action="legacy_alert_reconciled",
                    actor="reconciliation_utility",
                    details={
                        **original_snapshot,
                        "new_status": outcome_status,
                        "recomputed_rules": recomputed_rule_ids,
                        "reason": reason.strip(),
                    },
                    demo_session_id=None,
                )
                if outcome_status == "superseded":
                    superseded_count += 1
                else:
                    dismissed_count += 1

    if dry_run:
        with db.no_autoflush:
            _run(commit_changes=False)
    else:
        try:
            _run(commit_changes=True)
            db.commit()
        except Exception:
            db.rollback()
            raise

    return {
        "dry_run": dry_run,
        "action": action,
        "pending_alerts_inspected": len(pending_alerts),
        "valid_pending_alerts_unchanged": valid_pending_count,
        "alerts_requiring_reconciliation": len(candidates),
        "refreshed_count": refreshed_count,
        "superseded_count": superseded_count,
        "dismissed_count": dismissed_count,
        "skipped_valid_for_supersede": skipped_valid_for_supersede,
        "reviewed_or_non_pending_preserved": len(total_reviewed_or_other),
        "servicenow_tasks_created": 0,
        "reconciliation_candidates": candidates,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Safe legacy pending alert reconciliation utility for Sentio."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply reconciliation updates to the database (default is read-only dry-run).",
    )
    parser.add_argument(
        "--action",
        choices=["refresh", "dismiss", "supersede"],
        default="refresh",
        help="Reconciliation action (default: refresh).",
    )
    parser.add_argument(
        "--reason",
        default=_DEFAULT_REASON,
        help="Documented reconciliation reason recorded in coordinator_notes and activity_logs.",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        report = reconcile_legacy_pending_alerts(
            db,
            action=args.action,
            reason=args.reason,
            dry_run=not args.apply,
        )
        print(json.dumps(report, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
