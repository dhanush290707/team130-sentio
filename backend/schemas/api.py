"""Pydantic v2 request and response schemas for the Sentio REST API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    app_name: str
    version: str
    environment: str
    database_status: str
    database_backend: str
    servicenow_mode: str
    timestamp: datetime


class StudentObservationOut(BaseModel):
    id: str
    checkin_id: str
    observed_at: datetime
    feedback_text: str
    self_reported_academic_difficulties: list[str]
    explicit_assistance_requested: bool
    requested_assistance_type: str | None
    nlp_analysis: dict[str, Any]


class SupportRequestOut(BaseModel):
    id: str
    request_id: str
    category: str
    department: str
    status: str
    days_waiting: int
    created_at: datetime
    resolved_at: datetime | None


class StudentSummary(BaseModel):
    id: str
    student_id: str
    name: str
    department: str
    year_of_study: str
    scenario_category: str
    consent_engagement_tracking: bool
    unresolved_requests_count: int
    max_days_waiting: int
    previous_support_interactions: int
    active_alerts_count: int = 0
    is_synthetic: bool = True


class StudentDetail(StudentSummary):
    engagement_history: dict[str, Any]
    observations: list[StudentObservationOut]
    support_requests: list[SupportRequestOut]
    created_at: datetime
    updated_at: datetime


class StudentListResponse(BaseModel):
    items: list[StudentSummary]
    total: int


class RecommendationOut(BaseModel):
    id: str
    alert_id: str
    recommended_support_action: str
    suggested_department: str
    reason_for_recommendation: str
    supporting_resource_references: list[dict[str, Any]]
    relevant_limitations: str
    llm_mode: str
    modified_by_coordinator: bool
    operational_priority: str | None = None
    updated_at: datetime


class RecommendationPatchRequest(BaseModel):
    recommended_support_action: str | None = Field(default=None, min_length=5, max_length=1000)
    suggested_department: str | None = Field(default=None, min_length=2, max_length=120)
    reason_for_recommendation: str | None = Field(default=None, min_length=5, max_length=1000)
    operational_priority: Literal["high", "medium", "low", "none"] | None = None
    priority_change_reason: str | None = Field(default=None, max_length=500)


class SupportActionOut(BaseModel):
    id: str
    alert_id: str
    alert_code: str | None = None
    student_id: str
    student_name: str | None = None
    servicenow_task_id: str | None
    servicenow_sys_id: str | None
    assigned_department: str
    short_description: str
    operational_priority: str
    status: str
    follow_up_notes: str | None
    mode: str
    simulated: bool
    sync_error: str | None
    retry_count: int
    created_at: datetime
    updated_at: datetime


class SupportActionListResponse(BaseModel):
    items: list[SupportActionOut]
    total: int


class SupportActionSyncRequest(BaseModel):
    follow_up_notes: str | None = Field(default=None, max_length=1000)


class AlertSummary(BaseModel):
    id: str
    alert_code: str
    student_id: str
    student_name: str
    department: str
    alert_title: str
    concise_summary: str
    operational_priority: str
    human_review_status: str
    ai_inference_mode: str
    triggered_rules_count: int
    signal_source: str = "unclassified"
    created_at: datetime
    updated_at: datetime


class AlertDetail(AlertSummary):
    coordinator_notes: str | None
    reviewed_at: datetime | None
    triggered_rules: list[dict[str, Any]]
    supporting_observations: list[str]
    relevant_activity_timeline: list[dict[str, Any]]
    information_sources: list[str]
    student_reported_facts: dict[str, Any]
    ml_demonstration_results: dict[str, Any]
    recommendation: RecommendationOut | None
    support_action: SupportActionOut | None


class AlertListResponse(BaseModel):
    items: list[AlertSummary]
    total: int


class AlertApproveRequest(BaseModel):
    coordinator_notes: str | None = Field(default=None, max_length=1000)


class AlertDismissRequest(BaseModel):
    coordinator_notes: str = Field(..., min_length=3, max_length=1000)


class AlertApproveResponse(BaseModel):
    alert: AlertDetail
    support_action: SupportActionOut


class DemoSessionCreateResponse(BaseModel):
    session_token: str
    expires_at: datetime
    servicenow_mode: Literal["mock"] = "mock"
    seeded_students: int
    seeded_alerts: int


class DemoScenarioItem(BaseModel):
    scenario_id: str
    title: str
    description: str


class DemoRunRequest(BaseModel):
    scenario_id: str = Field(..., min_length=2, max_length=64)


class DemoRunResponse(BaseModel):
    scenario_id: str
    scenario_title: str
    scenario_description: str
    alert_generated: bool
    student: StudentSummary
    triggered_rules: list[dict[str, Any]]
    ml_demonstration_results: dict[str, Any]
    feedback_analysis: dict[str, Any]
    alert: AlertDetail | None
    retrieved_resources: list[dict[str, Any]]


class DemoResetResponse(BaseModel):
    session_token: str
    status: str
    seeded_students: int
    seeded_alerts: int
    reset_at: datetime


class ActivityItem(BaseModel):
    id: str
    entity_type: str
    entity_id: str
    action: str
    actor: str
    details: dict[str, Any]
    created_at: datetime


class AlertActivityListResponse(BaseModel):
    items: list[ActivityItem]
    total: int


class DashboardResponse(BaseModel):
    total_students: int
    total_alerts: int
    pending_reviews: int
    approved_alerts: int
    dismissed_alerts: int
    unresolved_support_requests: int
    active_support_actions: int
    completed_support_actions: int
    priority_distribution: dict[str, int]
    department_distribution: dict[str, int]
    support_trends: list[dict[str, Any]]
    recent_activity: list[ActivityItem]


class ImpactComparisonItem(BaseModel):
    metric: str
    before_sentio_baseline: str
    with_sentio_simulated: str
    unit: str
    note: str


class ImpactResponse(BaseModel):
    simulated: bool = True
    disclaimer: str
    avg_unresolved_request_duration_days: float
    estimated_time_to_identify_hours: float
    estimated_time_to_initiate_assistance_hours: float
    total_alerts_processed: int
    coordinator_approved_actions: int
    comparisons: list[ImpactComparisonItem]
    reviewed_alerts: int = 0
    review_completion_rate_pct: float = 0.0
    review_status_distribution: dict[str, int] = Field(default_factory=dict)
    support_department_distribution: dict[str, int] = Field(default_factory=dict)
    signal_source_distribution: dict[str, int] = Field(default_factory=dict)
    ai_provenance_distribution: dict[str, int] = Field(default_factory=dict)
    ai_provenance_raw: dict[str, int] = Field(default_factory=dict)
    support_action_source_distribution: dict[str, int] = Field(default_factory=dict)
    support_action_status_distribution: dict[str, int] = Field(default_factory=dict)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=80)
    password: str = Field(..., min_length=1, max_length=256)


class CoordinatorUserOut(BaseModel):
    id: str
    username: str
    display_name: str
    role: str
    csrf_token: str
    expires_at: datetime


class LoginResponse(BaseModel):
    user: CoordinatorUserOut
    message: str = "Authenticated successfully."


class LogoutResponse(BaseModel):
    message: str = "Logged out successfully."
