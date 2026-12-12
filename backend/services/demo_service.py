"""Isolated public Try Demo session management service."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

import anyio
from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from backend.config import get_settings
from backend.data import get_demo_scenario
from backend.ml import run_demo_scenario
from backend.models import (
    ActivityLog,
    DemoSession,
    EarlyWarningAlert,
    Recommendation,
    Student,
    SupportAction,
)
from backend.schemas import DemoResetResponse, DemoRunResponse, DemoSessionCreateResponse
from backend.services.ai_orchestrator import persist_alert_from_ai_output, upsert_student_from_dict
from backend.services.seeding import seed_cohort_for_session
from backend.services.serializers import (
    record_activity,
    serialize_alert_detail,
    serialize_student_summary,
)


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def cleanup_expired_sessions(db: Session) -> int:
    """Delete expired demo sessions and their cascade-owned records."""
    now = datetime.now(timezone.utc)
    expired = db.execute(
        select(DemoSession).where(DemoSession.expires_at <= now)
    ).scalars().all()
    count = len(expired)
    if count > 0:
        db.execute(
            delete(DemoSession)
            .where(DemoSession.expires_at <= now)
            .execution_options(synchronize_session="fetch")
        )
        db.commit()
    return count


def create_demo_session(db: Session) -> DemoSessionCreateResponse:
    """Create a new isolated demo session seeded with synthetic data."""
    cleanup_expired_sessions(db)
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.demo_session_ttl_minutes)
    token = secrets.token_urlsafe(24)

    session = DemoSession(
        session_token=token,
        is_active=True,
        created_at=now,
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    seeded_students, seeded_alerts = seed_cohort_for_session(
        db, demo_session_id=session.id, num_students=12, seed=42
    )
    return DemoSessionCreateResponse(
        session_token=session.session_token,
        expires_at=expires_at,
        servicenow_mode="mock",
        seeded_students=seeded_students,
        seeded_alerts=seeded_alerts,
    )


def validate_demo_session(db: Session, session_token: str) -> DemoSession:
    """Validate an X-Demo-Session token; raise 401 if invalid or expired."""
    session = db.execute(
        select(DemoSession).where(DemoSession.session_token == session_token.strip())
    ).scalar_one_or_none()
    if session is None or not session.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or inactive demo session token.",
        )
    if _ensure_utc(session.expires_at) <= datetime.now(timezone.utc):
        session.is_active = False
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Demo session has expired. Please create a new demo session.",
        )
    return session


async def run_demo_scenario_for_session(
    db: Session,
    session: DemoSession,
    scenario_id: str,
) -> DemoRunResponse:
    """Execute a predefined scenario in an isolated demo session."""
    try:
        get_demo_scenario(scenario_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    db.commit()
    result = await anyio.to_thread.run_sync(run_demo_scenario, scenario_id)

    student_data = result["input_observations"]
    scenario_cat = "normal" if scenario_id == "normal" else "emerging_support_need"
    student = upsert_student_from_dict(
        db,
        student_data,
        demo_session_id=session.id,
        scenario_category=scenario_cat,
    )

    persisted_alert = None
    if result.get("explainable_alert"):
        persisted_alert = persist_alert_from_ai_output(
            db,
            student,
            result["explainable_alert"],
            demo_session_id=session.id,
        )

    session.last_scenario_id = scenario_id
    record_activity(
        db,
        entity_type="demo_session",
        entity_id=scenario_id,
        action="demo_scenario_executed",
        actor="demo_visitor",
        details={
            "student_id": student.student_id,
            "alert_generated": bool(result.get("alert_generated")),
        },
        demo_session_id=session.id,
    )
    db.commit()

    alert_detail = None
    if persisted_alert is not None:
        refreshed = db.execute(
            select(EarlyWarningAlert)
            .options(
                joinedload(EarlyWarningAlert.student),
                joinedload(EarlyWarningAlert.recommendation),
                joinedload(EarlyWarningAlert.support_action),
            )
            .where(EarlyWarningAlert.id == persisted_alert.id)
        ).scalar_one()
        alert_detail = serialize_alert_detail(refreshed)

    return DemoRunResponse(
        scenario_id=result["scenario_id"],
        scenario_title=result["scenario_title"],
        scenario_description=result["scenario_description"],
        alert_generated=bool(result["alert_generated"]),
        student=serialize_student_summary(student, 1 if alert_detail else 0),
        triggered_rules=result["triggered_rules"],
        ml_demonstration_results=result["ml_demonstration_results"],
        feedback_analysis=result["feedback_analysis"],
        alert=alert_detail,
        retrieved_resources=result["retrieved_resources"],
    )


def reset_demo_session(db: Session, session: DemoSession) -> DemoResetResponse:
    """Reset only the specified demo session's synthetic data and re-seed."""
    db.execute(delete(SupportAction).where(SupportAction.demo_session_id == session.id))
    db.execute(delete(Recommendation).where(Recommendation.demo_session_id == session.id))
    db.execute(delete(EarlyWarningAlert).where(EarlyWarningAlert.demo_session_id == session.id))
    db.execute(delete(ActivityLog).where(ActivityLog.demo_session_id == session.id))
    db.execute(delete(Student).where(Student.demo_session_id == session.id))
    session.last_scenario_id = None
    db.commit()

    seeded_students, seeded_alerts = seed_cohort_for_session(
        db, demo_session_id=session.id, num_students=12, seed=42
    )
    return DemoResetResponse(
        session_token=session.session_token,
        status="reset_complete",
        seeded_students=seeded_students,
        seeded_alerts=seeded_alerts,
        reset_at=datetime.now(timezone.utc),
    )
