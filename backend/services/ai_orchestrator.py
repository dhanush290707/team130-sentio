"""Orchestration service connecting existing AI/ML, NLP, RAG, and Nemotron modules to DB."""

from __future__ import annotations

import uuid
from typing import Any

import anyio
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.ml import generate_explainable_alert
from backend.models import (
    EarlyWarningAlert,
    Recommendation,
    Student,
    StudentObservation,
    SupportRequest,
)
from backend.nlp import analyze_feedback
from backend.services.serializers import parse_iso_datetime, record_activity


def student_orm_to_dict(student: Student) -> dict[str, Any]:
    """Convert a Student ORM entity and relations to the dict expected by backend.ml."""
    return {
        "student_id": student.student_id,
        "name": student.name,
        "department": student.department,
        "year_of_study": student.year_of_study,
        "scenario_category": student.scenario_category,
        "consent_engagement_tracking": student.consent_engagement_tracking,
        "engagement_history": student.engagement_history or {},
        "voluntary_checkins": [
            {
                "checkin_id": obs.checkin_id,
                "timestamp": obs.observed_at.isoformat(),
                "feedback_text": obs.feedback_text,
                "self_reported_academic_difficulties": obs.self_reported_academic_difficulties or [],
                "explicit_assistance_requested": obs.explicit_assistance_requested,
                "requested_assistance_type": obs.requested_assistance_type,
            }
            for obs in student.observations
        ],
        "support_requests": [
            {
                "request_id": req.request_id,
                "created_at": req.created_at.isoformat(),
                "category": req.category,
                "department": req.department,
                "status": req.status,
                "days_waiting": req.days_waiting,
                "resolved_at": req.resolved_at.isoformat() if req.resolved_at else None,
            }
            for req in student.support_requests
        ],
        "unresolved_requests_count": student.unresolved_requests_count,
        "max_days_waiting": student.max_days_waiting,
        "previous_support_interactions": student.previous_support_interactions,
        "is_synthetic": student.is_synthetic,
    }


def upsert_student_from_dict(
    db: Session,
    student_data: dict[str, Any],
    demo_session_id: str | None = None,
    scenario_category: str = "emerging_support_need",
) -> Student:
    """Insert or update a synthetic student record and its observations/requests."""
    stmt = select(Student).where(
        Student.student_id == student_data["student_id"],
        Student.demo_session_id == demo_session_id,
    )
    student = db.execute(stmt).scalar_one_or_none()

    if student is None:
        student = Student(
            student_id=student_data["student_id"],
            demo_session_id=demo_session_id,
            name=student_data.get("name", student_data["student_id"]),
            department=student_data.get("department", "General"),
            year_of_study=student_data.get("year_of_study", "Year 1"),
            scenario_category=student_data.get("scenario_category", scenario_category),
            consent_engagement_tracking=bool(student_data.get("consent_engagement_tracking", True)),
            engagement_history=student_data.get("engagement_history") or {},
            unresolved_requests_count=int(student_data.get("unresolved_requests_count", 0)),
            max_days_waiting=int(student_data.get("max_days_waiting", 0)),
            previous_support_interactions=int(student_data.get("previous_support_interactions", 0)),
            is_synthetic=True,
        )
        db.add(student)
        db.flush()
    else:
        student.name = student_data.get("name", student.name)
        student.department = student_data.get("department", student.department)
        student.year_of_study = student_data.get("year_of_study", student.year_of_study)
        student.scenario_category = student_data.get("scenario_category", scenario_category)
        student.consent_engagement_tracking = bool(
            student_data.get("consent_engagement_tracking", True)
        )
        student.engagement_history = student_data.get("engagement_history") or {}
        student.unresolved_requests_count = int(student_data.get("unresolved_requests_count", 0))
        student.max_days_waiting = int(student_data.get("max_days_waiting", 0))
        student.previous_support_interactions = int(
            student_data.get("previous_support_interactions", 0)
        )
        student.observations.clear()
        student.support_requests.clear()
        db.flush()

    for chk in student_data.get("voluntary_checkins") or []:
        feedback = chk.get("feedback_text", "")
        nlp_res = analyze_feedback(feedback)
        db.add(
            StudentObservation(
                student_pk=student.id,
                demo_session_id=demo_session_id,
                checkin_id=chk.get("checkin_id", f"CHK-{uuid.uuid4().hex[:6]}"),
                observed_at=parse_iso_datetime(chk.get("timestamp")),
                feedback_text=feedback,
                self_reported_academic_difficulties=chk.get("self_reported_academic_difficulties") or [],
                explicit_assistance_requested=bool(chk.get("explicit_assistance_requested", False)),
                requested_assistance_type=chk.get("requested_assistance_type"),
                nlp_analysis=nlp_res,
            )
        )

    for req in student_data.get("support_requests") or []:
        db.add(
            SupportRequest(
                student_pk=student.id,
                demo_session_id=demo_session_id,
                request_id=req.get("request_id", f"REQ-{uuid.uuid4().hex[:6]}"),
                category=req.get("category", "General Support"),
                department=req.get("department", student.department),
                status=req.get("status", "open"),
                days_waiting=int(req.get("days_waiting", 0)),
                created_at=parse_iso_datetime(req.get("created_at")),
                resolved_at=parse_iso_datetime(req["resolved_at"]) if req.get("resolved_at") else None,
            )
        )

    db.flush()
    return student


def persist_alert_from_ai_output(
    db: Session,
    student: Student,
    ai_alert: dict[str, Any],
    demo_session_id: str | None = None,
) -> EarlyWarningAlert | None:
    """Persist an explainable alert & recommendation, preventing duplicate active alerts."""
    if not ai_alert.get("alert_generated"):
        return None

    # Duplicate prevention: reuse existing pending alert for this student in this session
    existing_stmt = select(EarlyWarningAlert).where(
        EarlyWarningAlert.student_pk == student.id,
        EarlyWarningAlert.demo_session_id == demo_session_id,
        EarlyWarningAlert.human_review_status == "pending_coordinator_review",
    )
    existing = db.execute(existing_stmt).scalar_one_or_none()
    if existing is not None:
        return existing

    ai_rec_block = ai_alert.get("ai_generated_recommendations") or {}
    rec_payload = ai_rec_block.get("recommendation") or {}
    rec_assist = ai_alert.get("recommended_assistance") or {}
    llm_mode = str(ai_rec_block.get("llm_mode") or rec_payload.get("llm_mode") or "deterministic_fallback")

    alert = EarlyWarningAlert(
        alert_code=f"ALT-{uuid.uuid4().hex[:8].upper()}",
        student_pk=student.id,
        demo_session_id=demo_session_id,
        alert_title=ai_alert["alert_title"],
        concise_summary=ai_alert["concise_summary"],
        operational_priority=ai_alert["operational_priority"],
        human_review_status="pending_coordinator_review",
        triggered_rules=ai_alert.get("triggered_rules") or [],
        supporting_observations=ai_alert.get("supporting_observations") or [],
        relevant_activity_timeline=ai_alert.get("relevant_activity_timeline") or [],
        information_sources=ai_alert.get("information_sources") or [],
        student_reported_facts=ai_alert.get("student_reported_facts") or {},
        ml_demonstration_results=ai_alert.get("ml_demonstration_results") or {},
        ai_inference_mode=llm_mode,
    )
    db.add(alert)
    db.flush()

    recommendation = Recommendation(
        alert_id=alert.id,
        demo_session_id=demo_session_id,
        recommended_support_action=rec_assist.get(
            "recommended_support_action",
            "Coordinator review required to assign support.",
        ),
        suggested_department=rec_assist.get("suggested_department", "Student Wellbeing"),
        reason_for_recommendation=rec_assist.get(
            "reason_for_recommendation",
            "Triggered transparent early-warning rules.",
        ),
        supporting_resource_references=rec_assist.get("supporting_resource_references") or [],
        relevant_limitations=ai_alert.get("recommendation_limitations")
        or "Advisory only; requires coordinator approval.",
        llm_mode=str(rec_payload.get("llm_mode") or llm_mode),
        modified_by_coordinator=False,
    )
    db.add(recommendation)
    record_activity(
        db,
        entity_type="alert",
        entity_id=alert.alert_code,
        action="alert_generated",
        actor="ai_early_warning_engine",
        details={
            "student_id": student.student_id,
            "operational_priority": alert.operational_priority,
            "inference_mode": llm_mode,
        },
        demo_session_id=demo_session_id,
    )
    db.flush()
    return alert


async def run_ai_pipeline_for_student(
    db: Session,
    student: Student,
    demo_session_id: str | None = None,
) -> tuple[dict[str, Any], EarlyWarningAlert | None]:
    """Run blocking AI pipeline in a worker thread without holding open DB transactions."""
    student_dict = student_orm_to_dict(student)
    # Close any implicit read transaction before external AI call
    db.commit()
    ai_alert = await anyio.to_thread.run_sync(generate_explainable_alert, student_dict)
    persisted = persist_alert_from_ai_output(db, student, ai_alert, demo_session_id=demo_session_id)
    db.commit()
    if persisted is not None:
        db.refresh(persisted)
    return ai_alert, persisted
