"""Student query service for Sentio."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from backend.models import EarlyWarningAlert, Student
from backend.schemas import StudentDetail, StudentListResponse
from backend.services.serializers import serialize_student_detail, serialize_student_summary


def list_students(
    db: Session,
    demo_session_id: str | None = None,
    department: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> StudentListResponse:
    stmt = select(Student).where(Student.demo_session_id == demo_session_id)
    if department:
        stmt = stmt.where(Student.department == department)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Student.name.ilike(pattern),
                Student.student_id.ilike(pattern),
                Student.department.ilike(pattern),
            )
        )
    all_students = db.execute(stmt.order_by(Student.student_id.asc())).scalars().all()
    sliced = all_students[offset : offset + limit]

    alert_counts = dict(
        db.execute(
            select(EarlyWarningAlert.student_pk, func.count(EarlyWarningAlert.id))
            .where(
                EarlyWarningAlert.demo_session_id == demo_session_id,
                EarlyWarningAlert.human_review_status == "pending_coordinator_review",
            )
            .group_by(EarlyWarningAlert.student_pk)
        ).all()
    )

    return StudentListResponse(
        items=[serialize_student_summary(s, int(alert_counts.get(s.id, 0))) for s in sliced],
        total=len(all_students),
    )


def get_student_detail(
    db: Session,
    student_id: str,
    demo_session_id: str | None = None,
) -> StudentDetail:
    stmt = (
        select(Student)
        .options(
            joinedload(Student.observations),
            joinedload(Student.support_requests),
        )
        .where(
            or_(Student.id == student_id, Student.student_id == student_id),
            Student.demo_session_id == demo_session_id,
        )
    )
    student = db.execute(stmt).unique().scalar_one_or_none()
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")

    active_count = db.execute(
        select(func.count(EarlyWarningAlert.id)).where(
            EarlyWarningAlert.student_pk == student.id,
            EarlyWarningAlert.demo_session_id == demo_session_id,
            EarlyWarningAlert.human_review_status == "pending_coordinator_review",
        )
    ).scalar_one()
    return serialize_student_detail(student, int(active_count))
