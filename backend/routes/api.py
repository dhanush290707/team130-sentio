"""REST API route handlers for Sentio."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.data import list_demo_scenarios
from backend.database import check_database_health, get_db
from backend.models import DemoSession
from backend.routes.dependencies import get_optional_demo_session_id, require_demo_session
from backend.schemas import (
    AlertApproveRequest,
    AlertApproveResponse,
    AlertDetail,
    AlertDismissRequest,
    AlertListResponse,
    DashboardResponse,
    DemoResetResponse,
    DemoRunRequest,
    DemoRunResponse,
    DemoScenarioItem,
    DemoSessionCreateResponse,
    HealthResponse,
    ImpactResponse,
    RecommendationOut,
    RecommendationPatchRequest,
    StudentDetail,
    StudentListResponse,
    SupportActionListResponse,
    SupportActionOut,
    SupportActionSyncRequest,
)
from backend.services import (
    alert_service,
    demo_service,
    metrics_service,
    servicenow_service,
    student_service,
)

router = APIRouter(prefix="/api")


@router.get("/health", response_model=HealthResponse, tags=["Health"])
def health_check() -> HealthResponse:
    """Check API, database, and configured ServiceNow integration mode."""
    settings = get_settings()
    db_ok, db_msg = check_database_health()
    return HealthResponse(
        status="healthy" if db_ok else "degraded",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database_status=db_msg,
        database_backend="postgresql" if settings.is_postgres else "sqlite_fallback",
        servicenow_mode=settings.trusted_servicenow_mode,
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/dashboard", response_model=DashboardResponse, tags=["Dashboard"])
def get_dashboard(
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> DashboardResponse:
    """Retrieve aggregated coordinator dashboard metrics."""
    return metrics_service.get_dashboard_metrics(db, demo_session_id=demo_session_id)


@router.get("/students", response_model=StudentListResponse, tags=["Students"])
def list_students(
    department: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> StudentListResponse:
    """List synthetic student records for the active workspace or demo session."""
    return student_service.list_students(
        db,
        demo_session_id=demo_session_id,
        department=department,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get("/students/{student_id}", response_model=StudentDetail, tags=["Students"])
def get_student(
    student_id: str,
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> StudentDetail:
    """Retrieve detailed observations, requests, and engagement history for a student."""
    return student_service.get_student_detail(db, student_id, demo_session_id=demo_session_id)


@router.get("/alerts", response_model=AlertListResponse, tags=["Early Warnings"])
def list_alerts(
    status: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    department: str | None = Query(default=None),
    search: str | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> AlertListResponse:
    """Search, filter, and sort early warning alerts."""
    return alert_service.list_alerts(
        db,
        demo_session_id=demo_session_id,
        review_status=status,
        priority=priority,
        department=department,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.get("/alerts/{alert_id}", response_model=AlertDetail, tags=["Early Warnings"])
def get_alert(
    alert_id: str,
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> AlertDetail:
    """Retrieve full explainable evidence, RAG references, and ML demo context for an alert."""
    return alert_service.get_alert_detail(db, alert_id, demo_session_id=demo_session_id)


@router.patch(
    "/alerts/{alert_id}/recommendation",
    response_model=RecommendationOut,
    tags=["Early Warnings"],
)
def patch_recommendation(
    alert_id: str,
    payload: RecommendationPatchRequest,
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> RecommendationOut:
    """Modify a pending alert's recommended support action or department before approval."""
    return alert_service.modify_recommendation(
        db, alert_id, payload, demo_session_id=demo_session_id
    )


@router.post(
    "/alerts/{alert_id}/approve",
    response_model=AlertApproveResponse,
    tags=["Early Warnings"],
)
async def approve_alert(
    alert_id: str,
    payload: AlertApproveRequest | None = None,
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> AlertApproveResponse:
    """Approve an alert and create a ServiceNow support task."""
    notes = payload.coordinator_notes if payload else None
    return await alert_service.approve_alert(
        db, alert_id, coordinator_notes=notes, demo_session_id=demo_session_id
    )


@router.post("/alerts/{alert_id}/dismiss", response_model=AlertDetail, tags=["Early Warnings"])
def dismiss_alert(
    alert_id: str,
    payload: AlertDismissRequest,
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> AlertDetail:
    """Dismiss a pending alert with mandatory coordinator notes."""
    return alert_service.dismiss_alert(
        db, alert_id, coordinator_notes=payload.coordinator_notes, demo_session_id=demo_session_id
    )


@router.get("/support-actions", response_model=SupportActionListResponse, tags=["Support Actions"])
def list_support_actions(
    status: str | None = Query(default=None),
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> SupportActionListResponse:
    """List ServiceNow support actions created after coordinator approval."""
    return servicenow_service.list_support_actions(
        db, demo_session_id=demo_session_id, status_filter=status
    )


@router.get(
    "/support-actions/{action_id}",
    response_model=SupportActionOut,
    tags=["Support Actions"],
)
def get_support_action(
    action_id: str,
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> SupportActionOut:
    """Retrieve a single ServiceNow support action."""
    return servicenow_service.get_support_action_detail(
        db, action_id, demo_session_id=demo_session_id
    )


@router.post(
    "/support-actions/{action_id}/sync",
    response_model=SupportActionOut,
    tags=["Support Actions"],
)
async def sync_support_action(
    action_id: str,
    payload: SupportActionSyncRequest | None = None,
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> SupportActionOut:
    """Synchronize task status and follow-up notes with ServiceNow."""
    notes = payload.follow_up_notes if payload else None
    return await servicenow_service.sync_support_action_status(
        db, action_id, demo_session_id=demo_session_id, follow_up_notes=notes
    )


@router.post(
    "/support-actions/{action_id}/retry",
    response_model=SupportActionOut,
    tags=["Support Actions"],
)
async def retry_support_action(
    action_id: str,
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> SupportActionOut:
    """Safely retry ServiceNow task creation for an approved alert whose task creation failed."""
    return await servicenow_service.retry_failed_support_action(
        db, action_id, demo_session_id=demo_session_id
    )


@router.post("/demo/session", response_model=DemoSessionCreateResponse, tags=["Demo"])
def create_demo_session(db: Session = Depends(get_db)) -> DemoSessionCreateResponse:
    """Create an isolated Try Demo session seeded with synthetic data (mock ServiceNow only)."""
    return demo_service.create_demo_session(db)


@router.get("/demo/scenarios", response_model=list[DemoScenarioItem], tags=["Demo"])
def get_demo_scenarios() -> list[DemoScenarioItem]:
    """List predefined synthetic demo scenarios."""
    return [DemoScenarioItem(**item) for item in list_demo_scenarios()]


@router.post("/demo/run", response_model=DemoRunResponse, tags=["Demo"])
async def run_demo(
    payload: DemoRunRequest,
    session: DemoSession = Depends(require_demo_session),
    db: Session = Depends(get_db),
) -> DemoRunResponse:
    """Execute a predefined synthetic scenario inside the caller's isolated demo session."""
    return await demo_service.run_demo_scenario_for_session(db, session, payload.scenario_id)


@router.post("/demo/reset", response_model=DemoResetResponse, tags=["Demo"])
def reset_demo(
    session: DemoSession = Depends(require_demo_session),
    db: Session = Depends(get_db),
) -> DemoResetResponse:
    """Reset only the caller's isolated demo session data."""
    return demo_service.reset_demo_session(db, session)


@router.get("/impact", response_model=ImpactResponse, tags=["Impact"])
def get_impact(
    demo_session_id: str | None = Depends(get_optional_demo_session_id),
    db: Session = Depends(get_db),
) -> ImpactResponse:
    """Retrieve operational latency metrics and clearly labelled simulated impact comparisons."""
    return metrics_service.get_impact_metrics(db, demo_session_id=demo_session_id)
