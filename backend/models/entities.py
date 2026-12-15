"""SQLAlchemy 2.0 ORM models for Sentio.

Uses native PostgreSQL JSONB with a JSON variant fallback for SQLite unit tests.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database.session import Base

JSON_TYPE = JSONB().with_variant(JSON(), "sqlite")


class UTCDateTime(TypeDecorator):
    """Store and return timezone-aware UTC datetimes consistently on SQLite and PostgreSQL."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class DemoSession(Base):
    """Isolated visitor session for the public Try Demo experience."""

    __tablename__ = "demo_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    session_token: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_scenario_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True, nullable=False)


class Student(Base):
    """Synthetic student profile and consent-based engagement snapshot."""

    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint("student_id", "demo_session_id", name="uq_student_per_session"),
        Index("ix_students_session_dept", "demo_session_id", "department"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    student_id: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    demo_session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("demo_sessions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    department: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    year_of_study: Mapped[str] = mapped_column(String(40), nullable=False)
    scenario_category: Mapped[str] = mapped_column(String(40), default="normal", nullable=False)
    consent_engagement_tracking: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    engagement_history: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    unresolved_requests_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_days_waiting: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    previous_support_interactions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    observations: Mapped[list["StudentObservation"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )
    support_requests: Mapped[list["SupportRequest"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )
    alerts: Mapped[list["EarlyWarningAlert"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )


class StudentObservation(Base):
    """Voluntary student check-in and NLP-extracted feedback observation."""

    __tablename__ = "student_observations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    student_pk: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="CASCADE"), index=True, nullable=False
    )
    demo_session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("demo_sessions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    checkin_id: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow, nullable=False)
    feedback_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    self_reported_academic_difficulties: Mapped[list[str]] = mapped_column(
        JSON_TYPE, default=list, nullable=False
    )
    explicit_assistance_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    requested_assistance_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    nlp_analysis: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)

    student: Mapped["Student"] = relationship(back_populates="observations")


class SupportRequest(Base):
    """Student support request history item."""

    __tablename__ = "support_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    student_pk: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="CASCADE"), index=True, nullable=False
    )
    demo_session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("demo_sessions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(120), nullable=False)
    department: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    days_waiting: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    student: Mapped["Student"] = relationship(back_populates="support_requests")


class EarlyWarningAlert(Base):
    """Explainable early warning alert requiring human coordinator review."""

    __tablename__ = "early_warning_alerts"
    __table_args__ = (
        Index("ix_alerts_session_status_prio", "demo_session_id", "human_review_status", "operational_priority"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    alert_code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    student_pk: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="CASCADE"), index=True, nullable=False
    )
    demo_session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("demo_sessions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    alert_title: Mapped[str] = mapped_column(String(255), nullable=False)
    concise_summary: Mapped[str] = mapped_column(Text, nullable=False)
    operational_priority: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    human_review_status: Mapped[str] = mapped_column(
        String(40), default="pending_coordinator_review", index=True, nullable=False
    )
    coordinator_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    triggered_rules: Mapped[list[dict[str, Any]]] = mapped_column(JSON_TYPE, default=list, nullable=False)
    supporting_observations: Mapped[list[str]] = mapped_column(JSON_TYPE, default=list, nullable=False)
    relevant_activity_timeline: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON_TYPE, default=list, nullable=False
    )
    information_sources: Mapped[list[str]] = mapped_column(JSON_TYPE, default=list, nullable=False)
    student_reported_facts: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    ml_demonstration_results: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    ai_inference_mode: Mapped[str] = mapped_column(String(80), default="deterministic_fallback", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    student: Mapped["Student"] = relationship(back_populates="alerts")
    recommendation: Mapped["Recommendation | None"] = relationship(
        back_populates="alert", uselist=False, cascade="all, delete-orphan"
    )
    support_action: Mapped["SupportAction | None"] = relationship(
        back_populates="alert", uselist=False, cascade="all, delete-orphan"
    )


class Recommendation(Base):
    """RAG-grounded support recommendation attached to an alert."""

    __tablename__ = "recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    alert_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("early_warning_alerts.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    demo_session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("demo_sessions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    recommended_support_action: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_department: Mapped[str] = mapped_column(String(120), nullable=False)
    reason_for_recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_resource_references: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON_TYPE, default=list, nullable=False
    )
    relevant_limitations: Mapped[str] = mapped_column(Text, nullable=False)
    llm_mode: Mapped[str] = mapped_column(String(80), default="deterministic_fallback", nullable=False)
    modified_by_coordinator: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    alert: Mapped["EarlyWarningAlert"] = relationship(back_populates="recommendation")


class SupportAction(Base):
    """ServiceNow support task created after explicit coordinator approval."""

    __tablename__ = "support_actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    alert_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("early_warning_alerts.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    student_pk: Mapped[str] = mapped_column(
        String(36), ForeignKey("students.id", ondelete="CASCADE"), index=True, nullable=False
    )
    demo_session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("demo_sessions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    servicenow_task_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    servicenow_sys_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assigned_department: Mapped[str] = mapped_column(String(120), nullable=False)
    short_description: Mapped[str] = mapped_column(String(255), nullable=False)
    operational_priority: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(64), default="New", index=True, nullable=False)
    follow_up_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    mode: Mapped[str] = mapped_column(String(20), default="mock", nullable=False)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    alert: Mapped["EarlyWarningAlert"] = relationship(back_populates="support_action")


class ActivityLog(Base):
    """Audit trail of coordinator reviews, alert generation, and ServiceNow syncs."""

    __tablename__ = "activity_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    demo_session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("demo_sessions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    entity_type: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(80), default="system", nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow, index=True, nullable=False)


class CoordinatorUser(Base):
    """Preconfigured university wellbeing coordinator or competition reviewer account."""

    __tablename__ = "coordinator_users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(40), default="coordinator", nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    sessions: Mapped[list["CoordinatorSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class CoordinatorSession(Base):
    """Expiring, revocable server-side session backed by HTTP-only cookie."""

    __tablename__ = "coordinator_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("coordinator_users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    csrf_token: Mapped[str] = mapped_column(String(64), nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    user: Mapped["CoordinatorUser"] = relationship(back_populates="sessions")
