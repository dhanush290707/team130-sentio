"""Fast synthetic database seeding reusing the AI/ML dataset & RAG modules."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.data import generate_synthetic_dataset
from backend.ml import detect_early_warnings
from backend.models import EarlyWarningAlert, Recommendation, Student
from backend.rag import retrieve_support_resources
from backend.services.ai_orchestrator import upsert_student_from_dict
from backend.services.serializers import record_activity


def seed_cohort_for_session(
    db: Session,
    demo_session_id: str | None = None,
    num_students: int = 16,
    seed: int = 42,
) -> tuple[int, int]:
    """Seed synthetic students and fast initial alerts for a session if empty.

    Uses local rules + Isolation Forest + FAISS retrieval (no external LLM calls)
    so startup and demo session creation complete in <200ms.
    """
    existing_count = db.execute(
        select(func.count(Student.id)).where(Student.demo_session_id == demo_session_id)
    ).scalar_one()
    if existing_count > 0:
        alert_count = db.execute(
            select(func.count(EarlyWarningAlert.id)).where(
                EarlyWarningAlert.demo_session_id == demo_session_id
            )
        ).scalar_one()
        return 0, int(alert_count)

    dataset = generate_synthetic_dataset(num_students=num_students, seed=seed, save_to_disk=False)
    seeded_students = 0
    seeded_alerts = 0

    for student_data in dataset["students"]:
        student = upsert_student_from_dict(
            db,
            student_data,
            demo_session_id=demo_session_id,
            scenario_category=student_data.get("scenario_category", "normal"),
        )
        seeded_students += 1

        hybrid = detect_early_warnings(student_data)
        triggered = hybrid["triggered_rules"]
        if not triggered:
            continue

        checkins = student_data.get("voluntary_checkins") or []
        latest_chk = checkins[-1] if checkins else {}
        feedback = latest_chk.get("feedback_text", "")
        assist_type = latest_chk.get("requested_assistance_type") or "Student Wellbeing"

        resources = retrieve_support_resources(f"{feedback} {assist_type}", top_k=2)
        top_res = resources[0] if resources else None
        refs = [
            {
                "resource_id": r["resource_id"],
                "title": r["title"],
                "department": r["department"],
            }
            for r in resources
        ]

        max_wait = int(student_data.get("max_days_waiting", 0))
        unresolved = int(student_data.get("unresolved_requests_count", 0))
        priority = "high" if (max_wait >= 14 or unresolved >= 2) else "medium"

        timeline: list[dict[str, Any]] = []
        for req in student_data.get("support_requests") or []:
            timeline.append(
                {
                    "timestamp": req["created_at"],
                    "source": "Support Request History",
                    "event": f"Support request {req['request_id']} ({req['category']}) — {req['status']}",
                }
            )
        if latest_chk.get("timestamp"):
            timeline.append(
                {
                    "timestamp": latest_chk["timestamp"],
                    "source": "Voluntary Check-In",
                    "event": f"Check-in {latest_chk.get('checkin_id')} submitted",
                }
            )
        timeline.sort(key=lambda e: e["timestamp"])

        alert = EarlyWarningAlert(
            alert_code=f"ALT-{uuid.uuid4().hex[:8].upper()}",
            student_pk=student.id,
            demo_session_id=demo_session_id,
            alert_title=f"Early Support Needed: {student.name} ({student.department})",
            concise_summary=(
                f"Triggered {len(triggered)} early-warning rule(s): "
                + "; ".join(r["reason"] for r in triggered[:2])
            ),
            operational_priority=priority,
            human_review_status="pending_coordinator_review",
            triggered_rules=triggered,
            supporting_observations=[
                obs for r in triggered for obs in r.get("supporting_observations", [])
            ],
            relevant_activity_timeline=timeline,
            information_sources=[
                "Voluntary Student Check-Ins",
                "Support Request History",
                "University Knowledge Base (FAISS RAG)",
            ],
            student_reported_facts={
                "latest_feedback_text": feedback,
                "self_reported_academic_difficulties": latest_chk.get(
                    "self_reported_academic_difficulties", []
                ),
                "explicit_assistance_requested": bool(
                    latest_chk.get("explicit_assistance_requested", False)
                ),
                "requested_assistance_types": [assist_type] if assist_type else [],
            },
            ml_demonstration_results=hybrid["ml_demonstration"],
            ai_inference_mode="deterministic_seed",
        )
        db.add(alert)
        db.flush()

        db.add(
            Recommendation(
                alert_id=alert.id,
                demo_session_id=demo_session_id,
                recommended_support_action=(
                    f"Route coordinator-approved outreach to {top_res['department']} via {top_res['title']}."
                    if top_res
                    else "Coordinator review required to assign support."
                ),
                suggested_department=top_res["department"] if top_res else assist_type,
                reason_for_recommendation=(
                    f"Matched university resource '{top_res['title']}' based on observed support signals."
                    if top_res
                    else "Matched based on explicit student request."
                ),
                supporting_resource_references=refs,
                relevant_limitations=(
                    top_res.get("limitations", "Advisory only; requires coordinator approval.")
                    if top_res
                    else "Advisory only; requires coordinator approval."
                ),
                llm_mode="deterministic_seed",
                modified_by_coordinator=False,
            )
        )
        seeded_alerts += 1

    record_activity(
        db,
        entity_type="system",
        entity_id=demo_session_id or "default",
        action="cohort_seeded",
        actor="system",
        details={"seeded_students": seeded_students, "seeded_alerts": seeded_alerts},
        demo_session_id=demo_session_id,
    )
    db.commit()
    return seeded_students, seeded_alerts
