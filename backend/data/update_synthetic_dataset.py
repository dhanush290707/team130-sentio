"""Explicit, idempotent synthetic dataset enrichment utility for Sentio.

Safe by default (--dry-run performs read-only SELECTs with zero DB writes).
Never resets or deletes existing alerts, coordinator decisions, or support actions.
Never fabricates ServiceNow task numbers or live sync results.

Run manually when ready to inspect or apply:
    pipenv run python -m backend.data.update_synthetic_dataset
    pipenv run python -m backend.data.update_synthetic_dataset --apply
"""

from __future__ import annotations

import argparse
import json
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.data.synthetic_generator import generate_synthetic_dataset
from backend.database import SessionLocal
from backend.ml import detect_early_warnings
from backend.models import EarlyWarningAlert, Recommendation, Student, SupportAction
from backend.rag import retrieve_support_resources
from backend.services.ai_orchestrator import upsert_student_from_dict
from backend.services.serializers import record_activity

_ACTIVE_STATUSES = ("Open", "In Progress", "Pending")


def _compute_priority(student_data: dict[str, Any], triggered_rules: list[dict[str, Any]]) -> str:
    support_requests = student_data.get("support_requests") or []
    unresolved = [r for r in support_requests if r.get("status") in {"open", "in_progress"}]
    max_wait = max((int(r.get("days_waiting", 0)) for r in unresolved), default=0)
    checkins = student_data.get("voluntary_checkins") or []
    explicit_req = any(bool(c.get("explicit_assistance_requested")) for c in checkins)
    if max_wait >= 14 or len(unresolved) >= 2:
        return "high"
    if explicit_req or len(unresolved) >= 1 or max_wait >= 7:
        return "medium"
    if triggered_rules:
        return "low"
    return "none"


def _build_timeline(student_data: dict[str, Any]) -> list[dict[str, Any]]:
    timeline: list[dict[str, Any]] = []
    for req in student_data.get("support_requests") or []:
        if req.get("created_at"):
            timeline.append(
                {
                    "timestamp": req["created_at"],
                    "source": "Support Request History",
                    "event": f"Support request {req['request_id']} ({req['category']}) — {req['status']}",
                }
            )
    for chk in student_data.get("voluntary_checkins") or []:
        if chk.get("timestamp"):
            timeline.append(
                {
                    "timestamp": chk["timestamp"],
                    "source": "Voluntary Check-In",
                    "event": f"Check-in {chk.get('checkin_id')} submitted",
                }
            )
    timeline.sort(key=lambda e: e["timestamp"])
    return timeline


def _select_recommendation_for_student(
    student_data: dict[str, Any],
    triggered_rules: list[dict[str, Any]],
) -> dict[str, Any]:
    """Select grounded academic/support resources via FAISS without clinical assumptions."""
    rule_ids = {r.get("rule_id") for r in triggered_rules}
    checkins = student_data.get("voluntary_checkins") or []
    latest_chk = checkins[-1] if checkins else {}
    feedback = latest_chk.get("feedback_text", "")
    assist_type = latest_chk.get("requested_assistance_type")

    # Engagement-only observations default to optional Academic Advising or Peer Tutoring
    if rule_ids == {"RULE_CONSENT_ENGAGEMENT_CHANGE"} and not feedback and not assist_type:
        resources = retrieve_support_resources("academic advising peer mentoring tutoring", top_k=3)
        academic_only = [
            r for r in resources if r["resource_id"] in {"KB-RES-001", "KB-RES-002", "KB-RES-007"}
        ] or resources[:2]
        top_res = academic_only[0]
        return {
            "recommended_support_action": (
                f"Optional coordinator-approved outreach: offer voluntary {top_res['department']} "
                f"check-in via {top_res['title']}."
            ),
            "suggested_department": top_res["department"],
            "reason_for_recommendation": (
                "Direct observation shows sustained multi-week decline in consent-based academic "
                "engagement relative to the student's individual baseline. Uncertainty: academic "
                "metrics do not indicate underlying causes (alternative explanations include "
                "offline study or schedule adjustments)."
            ),
            "supporting_resource_references": [
                {
                    "resource_id": r["resource_id"],
                    "title": r["title"],
                    "department": r["department"],
                }
                for r in academic_only[:2]
            ],
            "relevant_limitations": (
                f"{top_res.get('limitations', 'Advisory only.')} "
                "Voluntary academic support only; requires explicit coordinator approval."
            ),
        }

    query = " ".join(
        filter(
            None,
            [
                feedback,
                assist_type,
                " ".join(obs for r in triggered_rules for obs in r.get("supporting_observations", [])),
            ],
        )
    )
    resources = retrieve_support_resources(query or "academic advising", top_k=2)
    top_res = resources[0] if resources else None
    return {
        "recommended_support_action": (
            f"Offer coordinator-approved outreach to {top_res['department']} via {top_res['title']}."
            if top_res
            else "Coordinator review required to assign appropriate academic support."
        ),
        "suggested_department": top_res["department"] if top_res else (assist_type or "Academic Advising"),
        "reason_for_recommendation": (
            f"Matched university resource '{top_res['title']}' based on observed support rules."
            if top_res
            else "Matched based on observed support request history."
        ),
        "supporting_resource_references": [
            {
                "resource_id": r["resource_id"],
                "title": r["title"],
                "department": r["department"],
            }
            for r in resources
        ],
        "relevant_limitations": (
            f"{top_res.get('limitations', 'Advisory only.')} Requires explicit coordinator approval."
            if top_res
            else "Advisory only; requires explicit coordinator approval."
        ),
    }


def update_baseline_synthetic_dataset(
    db: Session,
    num_students: int = 100,
    seed: int = 42,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Idempotently enrich/expand baseline (demo_session_id IS NULL) synthetic data.

    In dry_run=True, executes strictly read-only queries with no DB modifications.
    """
    dataset = generate_synthetic_dataset(num_students=num_students, seed=seed, save_to_disk=False)
    generated_students = dataset["students"]

    # Read existing baseline state (read-only)
    existing_students = db.execute(
        select(Student).where(Student.demo_session_id.is_(None))
    ).scalars().all()
    existing_by_id = {s.student_id: s for s in existing_students}

    existing_alerts = db.execute(
        select(EarlyWarningAlert)
        .options(joinedload(EarlyWarningAlert.student), joinedload(EarlyWarningAlert.support_action))
        .where(EarlyWarningAlert.demo_session_id.is_(None))
    ).scalars().all()
    alerts_by_student_pk: dict[str, list[EarlyWarningAlert]] = {}
    for al in existing_alerts:
        alerts_by_student_pk.setdefault(al.student_pk, []).append(al)

    existing_actions = db.execute(
        select(SupportAction).where(SupportAction.demo_session_id.is_(None))
    ).scalars().all()

    students_to_insert = 0
    students_to_update = 0
    new_pending_alerts_by_rule: Counter[str] = Counter()
    new_pending_alerts_count = 0
    new_active_actions_count = 0
    new_completed_actions_count = 0
    outdated_pending_alerts: list[dict[str, Any]] = []
    skipped_duplicate_alerts = 0
    skipped_duplicate_actions = 0

    def _process(session_obj: Session | None) -> None:
        nonlocal students_to_insert, students_to_update, new_pending_alerts_count
        nonlocal new_active_actions_count, new_completed_actions_count
        nonlocal skipped_duplicate_alerts, skipped_duplicate_actions

        active_idx = 0
        for stu_data in generated_students:
            sid = stu_data["student_id"]
            existing = existing_by_id.get(sid)
            hybrid = detect_early_warnings(stu_data)
            triggered = hybrid["triggered_rules"]
            cat = stu_data["scenario_category"]

            if existing is None:
                students_to_insert += 1
                if session_obj is not None:
                    student_orm = upsert_student_from_dict(
                        session_obj,
                        stu_data,
                        demo_session_id=None,
                        scenario_category=cat,
                    )
                else:
                    student_orm = None
                existing_stu_alerts: list[EarlyWarningAlert] = []
            else:
                has_weekly = isinstance(
                    (existing.engagement_history or {}).get("weekly_observations"), list
                )
                needs_update = (not has_weekly) or (existing.scenario_category != cat)
                if needs_update:
                    students_to_update += 1
                    if session_obj is not None:
                        existing.engagement_history = stu_data["engagement_history"]
                        existing.scenario_category = cat
                        existing.consent_engagement_tracking = bool(
                            stu_data["consent_engagement_tracking"]
                        )
                student_orm = existing
                existing_stu_alerts = alerts_by_student_pk.get(existing.id, [])

            # Audit existing pending alerts without overwriting them
            for al in existing_stu_alerts:
                if al.human_review_status == "pending_coordinator_review":
                    old_rules = sorted({r.get("rule_id", "") for r in (al.triggered_rules or [])})
                    new_rules = sorted({r.get("rule_id", "") for r in triggered})
                    if old_rules != new_rules or not hybrid["early_warning_flagged"]:
                        outdated_pending_alerts.append(
                            {
                                "alert_code": al.alert_code,
                                "student_id": sid,
                                "existing_rules": old_rules,
                                "recomputed_rules": new_rules,
                                "reason": (
                                    "Existing pending alert rules differ from refined 8-week "
                                    "detection engine; preserved for coordinator review."
                                ),
                            }
                        )

            # Duplicate prevention: if student already has any alert, do not create another
            if existing_stu_alerts:
                skipped_duplicate_alerts += 1
                if any(a.support_action is not None for a in existing_stu_alerts):
                    skipped_duplicate_actions += 1
                continue

            # Case A: Historical active / completed synthetic support action records
            if cat in {"active_support_history", "resolved_support_request"}:
                is_resolved = cat == "resolved_support_request"
                if is_resolved:
                    new_completed_actions_count += 1
                    action_status = "Resolved"
                    hist_rules = [
                        {
                            "rule_id": "RULE_HISTORICAL_RESOLVED_NEED",
                            "reason": "Previously recorded academic support request resolved after outreach.",
                            "supporting_observations": [
                                f"Resolved request in {stu_data['department']} (seeded history)."
                            ],
                            "timestamps": [
                                r["created_at"] for r in (stu_data.get("support_requests") or [])
                            ],
                            "suggested_next_action": "No further action required; historical record.",
                        }
                    ]
                    notes = "[Seeded Synthetic History] Support need resolved; no live ServiceNow task."
                    follow_up = "[Seeded Synthetic History — Not a live ServiceNow task] Closed after academic advising follow-up."
                else:
                    new_active_actions_count += 1
                    action_status = _ACTIVE_STATUSES[active_idx % len(_ACTIVE_STATUSES)]
                    active_idx += 1
                    hist_rules = triggered or [
                        {
                            "rule_id": "RULE_UNRESOLVED_REQUESTS",
                            "reason": "Previously approved academic support outreach currently active.",
                            "supporting_observations": [
                                f"Active request in {stu_data['department']} (seeded history)."
                            ],
                            "timestamps": [
                                r["created_at"] for r in (stu_data.get("support_requests") or [])
                            ],
                            "suggested_next_action": "Continue departmental follow-up.",
                        }
                    ]
                    notes = "[Seeded Synthetic History] Coordinator approved outreach; seeded historical action."
                    follow_up = "[Seeded Synthetic History — Not a live ServiceNow task] Departmental follow-up underway."

                if session_obj is not None and student_orm is not None:
                    rec_data = _select_recommendation_for_student(stu_data, hist_rules)
                    alert_obj = EarlyWarningAlert(
                        alert_code=f"HIST-{uuid.uuid4().hex[:8].upper()}",
                        student_pk=student_orm.id,
                        demo_session_id=None,
                        alert_title=f"Historical Support Case: {student_orm.name} ({student_orm.department})",
                        concise_summary=hist_rules[0]["reason"],
                        operational_priority=_compute_priority(stu_data, hist_rules),
                        human_review_status="approved",
                        coordinator_notes=notes,
                        reviewed_at=datetime.now(timezone.utc),
                        triggered_rules=hist_rules,
                        supporting_observations=[
                            obs for r in hist_rules for obs in r.get("supporting_observations", [])
                        ],
                        relevant_activity_timeline=_build_timeline(stu_data),
                        information_sources=["Support Request History", "Seeded Synthetic History"],
                        student_reported_facts={"latest_feedback_text": ""},
                        ml_demonstration_results=hybrid["ml_demonstration"],
                        ai_inference_mode="historical_seed",
                    )
                    session_obj.add(alert_obj)
                    session_obj.flush()

                    session_obj.add(
                        Recommendation(
                            alert_id=alert_obj.id,
                            demo_session_id=None,
                            recommended_support_action=rec_data["recommended_support_action"],
                            suggested_department=rec_data["suggested_department"],
                            reason_for_recommendation=rec_data["reason_for_recommendation"],
                            supporting_resource_references=rec_data["supporting_resource_references"],
                            relevant_limitations=rec_data["relevant_limitations"],
                            llm_mode="historical_seed",
                            modified_by_coordinator=False,
                        )
                    )
                    session_obj.add(
                        SupportAction(
                            alert_id=alert_obj.id,
                            student_pk=student_orm.id,
                            demo_session_id=None,
                            servicenow_task_id=None,  # Never fabricate ServiceNow task numbers
                            servicenow_sys_id=None,
                            assigned_department=rec_data["suggested_department"],
                            short_description=rec_data["recommended_support_action"][:255],
                            operational_priority=alert_obj.operational_priority,
                            status=action_status,
                            follow_up_notes=follow_up,
                            mode="historical_seed",
                            simulated=True,
                        )
                    )
                continue

            # Case B: Natural evidence-grounded pending warnings from refined rule engine
            if hybrid["early_warning_flagged"]:
                new_pending_alerts_count += 1
                for r in triggered:
                    new_pending_alerts_by_rule[r["rule_id"]] += 1

                if session_obj is not None and student_orm is not None:
                    rec_data = _select_recommendation_for_student(stu_data, triggered)
                    checkins = stu_data.get("voluntary_checkins") or []
                    latest_chk = checkins[-1] if checkins else {}
                    alert_obj = EarlyWarningAlert(
                        alert_code=f"ALT-{uuid.uuid4().hex[:8].upper()}",
                        student_pk=student_orm.id,
                        demo_session_id=None,
                        alert_title=f"Early Support Needed: {student_orm.name} ({student_orm.department})",
                        concise_summary="; ".join(r["reason"] for r in triggered[:2]),
                        operational_priority=_compute_priority(stu_data, triggered),
                        human_review_status="pending_coordinator_review",
                        triggered_rules=triggered,
                        supporting_observations=[
                            obs for r in triggered for obs in r.get("supporting_observations", [])
                        ],
                        relevant_activity_timeline=_build_timeline(stu_data),
                        information_sources=[
                            "Consent-Based Academic Engagement"
                            if stu_data["consent_engagement_tracking"]
                            else "Support Request History",
                            "University Knowledge Base (FAISS RAG)",
                        ],
                        student_reported_facts={
                            "latest_feedback_text": latest_chk.get("feedback_text", ""),
                            "self_reported_academic_difficulties": latest_chk.get(
                                "self_reported_academic_difficulties", []
                            ),
                            "explicit_assistance_requested": bool(
                                latest_chk.get("explicit_assistance_requested", False)
                            ),
                            "requested_assistance_types": (
                                [latest_chk["requested_assistance_type"]]
                                if latest_chk.get("requested_assistance_type")
                                else []
                            ),
                        },
                        ml_demonstration_results=hybrid["ml_demonstration"],
                        ai_inference_mode="refined_rule_seed",
                    )
                    session_obj.add(alert_obj)
                    session_obj.flush()

                    session_obj.add(
                        Recommendation(
                            alert_id=alert_obj.id,
                            demo_session_id=None,
                            recommended_support_action=rec_data["recommended_support_action"],
                            suggested_department=rec_data["suggested_department"],
                            reason_for_recommendation=rec_data["reason_for_recommendation"],
                            supporting_resource_references=rec_data["supporting_resource_references"],
                            relevant_limitations=rec_data["relevant_limitations"],
                            llm_mode="refined_rule_seed",
                            modified_by_coordinator=False,
                        )
                    )

    if dry_run:
        with db.no_autoflush:
            _process(None)
    else:
        try:
            _process(db)
            record_activity(
                db,
                entity_type="system",
                entity_id="synthetic_enrichment",
                action="dataset_enriched",
                actor="system",
                details={
                    "students_inserted": students_to_insert,
                    "students_updated": students_to_update,
                    "new_pending_alerts": new_pending_alerts_count,
                    "new_active_historical_actions": new_active_actions_count,
                    "new_completed_historical_actions": new_completed_actions_count,
                },
                demo_session_id=None,
            )
            db.commit()
        except Exception:
            db.rollback()
            raise

    existing_pending = sum(
        1 for a in existing_alerts if a.human_review_status == "pending_coordinator_review"
    )
    existing_active_actions = sum(
        1
        for act in existing_actions
        if act.status not in {"Resolved", "Closed Incomplete", "Closed Skipped", "Failed"}
    )
    existing_completed_actions = sum(1 for act in existing_actions if act.status == "Resolved")

    return {
        "dry_run": dry_run,
        "existing_students": len(existing_students),
        "projected_students": len(existing_by_id.keys() | {s["student_id"] for s in generated_students}),
        "students_to_insert": students_to_insert,
        "students_to_update": students_to_update,
        "scenario_distribution": {
            k: v
            for k, v in dataset["summary"].items()
            if k.endswith("_count") and k not in {"consented_count", "unconsented_count"}
        },
        "consent_distribution": {
            "consented": dataset["summary"]["consented_count"],
            "unconsented": dataset["summary"]["unconsented_count"],
        },
        "existing_alerts": {
            "total": len(existing_alerts),
            "pending": existing_pending,
            "approved_or_dismissed": len(existing_alerts) - existing_pending,
        },
        "projected_alerts": {
            "total": len(existing_alerts) + new_pending_alerts_count + new_active_actions_count + new_completed_actions_count,
            "pending": existing_pending + new_pending_alerts_count,
            "new_pending_alerts": new_pending_alerts_count,
            "new_historical_approved_alerts": new_active_actions_count + new_completed_actions_count,
        },
        "new_alerts_by_triggering_rule": dict(sorted(new_pending_alerts_by_rule.items())),
        "outdated_pending_alerts_requiring_review": outdated_pending_alerts,
        "support_actions": {
            "existing_active": existing_active_actions,
            "existing_completed": existing_completed_actions,
            "new_active_historical": new_active_actions_count,
            "new_completed_historical": new_completed_actions_count,
            "projected_active": existing_active_actions + new_active_actions_count,
            "projected_completed": existing_completed_actions + new_completed_actions_count,
            "servicenow_task_ids_fabricated": 0,
            "mode_tag": "historical_seed",
        },
        "duplicate_prevention": {
            "skipped_students_with_existing_alerts": skipped_duplicate_alerts,
            "skipped_existing_support_actions": skipped_duplicate_actions,
            "idempotent": True,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Idempotent synthetic dataset enrichment for Sentio.")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Commit enrichment to the configured database (default is read-only dry-run).",
    )
    parser.add_argument("--num-students", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    db = SessionLocal()
    try:
        report = update_baseline_synthetic_dataset(
            db,
            num_students=args.num_students,
            seed=args.seed,
            dry_run=not args.apply,
        )
        print(json.dumps(report, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
