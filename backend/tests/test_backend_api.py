"""Comprehensive automated tests for Sentio FastAPI backend, DB, and workflows."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db
from backend.integrations.servicenow import reset_mock_store
from backend.main import app
from backend.services.auth_service import provision_coordinator_account, reset_login_rate_limits
from backend.services.seeding import seed_cohort_for_session

TEST_ENGINE = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=TEST_ENGINE, autocommit=False, autoflush=False)


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def _setup_test_db():
    reset_mock_store()
    reset_login_rate_limits()
    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)
    db = TestingSessionLocal()
    seed_cohort_for_session(db, demo_session_id=None, num_students=12, seed=42)
    provision_coordinator_account(
        db,
        username="test_coord",
        display_name="Test Coordinator",
        password="StrongTestPassword!123",
        role="coordinator",
    )
    db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with (
        patch("backend.main.engine", TEST_ENGINE),
        patch("backend.main.SessionLocal", TestingSessionLocal),
        patch(
            "backend.integrations.nvidia.nemotron_client._call_nemotron_json",
            return_value=(None, "mocked_for_test"),
        ),
    ):
        yield
    app.dependency_overrides.clear()
    reset_mock_store()
    reset_login_rate_limits()


@pytest.fixture()
def client():
    with TestClient(app) as tc:
        yield tc


@pytest.fixture()
def auth_client(client: TestClient) -> tuple[TestClient, dict[str, str]]:
    res = client.post(
        "/api/auth/login",
        json={"username": "test_coord", "password": "StrongTestPassword!123"},
    )
    assert res.status_code == 200
    csrf_token = res.json()["user"]["csrf_token"]
    return client, {"X-CSRF-Token": csrf_token}


def test_health_and_baseline_endpoints(auth_client: tuple[TestClient, dict[str, str]]):
    client, _ = auth_client
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"
    assert health.json()["servicenow_mode"] == "mock"

    students = client.get("/api/students")
    assert students.status_code == 200
    assert students.json()["total"] == 12

    first_id = students.json()["items"][0]["student_id"]
    detail = client.get(f"/api/students/{first_id}")
    assert detail.status_code == 200
    assert detail.json()["student_id"] == first_id


def test_alert_lifecycle_modify_approve_sync_and_invalid_transitions(
    auth_client: tuple[TestClient, dict[str, str]],
):
    client, csrf_headers = auth_client
    alerts = client.get("/api/alerts?status=pending_coordinator_review")
    assert alerts.status_code == 200
    assert alerts.json()["total"] >= 1

    alert_id = alerts.json()["items"][0]["id"]

    # Modify recommendation
    patch_res = client.patch(
        f"/api/alerts/{alert_id}/recommendation",
        headers=csrf_headers,
        json={
            "suggested_department": "Academic Advising",
            "recommended_support_action": "Schedule priority advisor check-in within 48 hours.",
        },
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["modified_by_coordinator"] is True

    # Approve alert -> creates ServiceNow mock task
    approve_res = client.post(
        f"/api/alerts/{alert_id}/approve",
        headers=csrf_headers,
        json={"coordinator_notes": "Approved for immediate outreach."},
    )
    assert approve_res.status_code == 200
    body = approve_res.json()
    assert body["alert"]["human_review_status"] == "approved"
    assert body["support_action"]["simulated"] is True
    assert body["support_action"]["servicenow_task_id"].startswith("SN-MOCK-")

    action_id = body["support_action"]["id"]

    # Duplicate approval must fail with 409
    dup_approve = client.post(f"/api/alerts/{alert_id}/approve", headers=csrf_headers)
    assert dup_approve.status_code == 409

    # Dismissing an already approved alert must fail with 409
    dismiss_res = client.post(
        f"/api/alerts/{alert_id}/dismiss",
        headers=csrf_headers,
        json={"coordinator_notes": "Too late"},
    )
    assert dismiss_res.status_code == 409

    # Sync support action
    sync_res = client.post(
        f"/api/support-actions/{action_id}/sync",
        headers=csrf_headers,
        json={"follow_up_notes": "Student contacted."},
    )
    assert sync_res.status_code == 200
    assert sync_res.json()["status"] == "In Progress"


def test_external_servicenow_failure_preserves_approval_and_allows_retry(
    auth_client: tuple[TestClient, dict[str, str]],
):
    client, csrf_headers = auth_client
    alerts = client.get("/api/alerts?status=pending_coordinator_review").json()
    alert_id = alerts["items"][0]["id"]

    with patch(
        "backend.services.servicenow_service.create_support_task",
        side_effect=RuntimeError("ServiceNow timeout"),
    ):
        fail_res = client.post(f"/api/alerts/{alert_id}/approve", headers=csrf_headers)

    assert fail_res.status_code == 200
    assert fail_res.json()["alert"]["human_review_status"] == "approved"
    assert fail_res.json()["support_action"]["status"] == "Failed"
    assert "RuntimeError" in fail_res.json()["support_action"]["sync_error"]

    action_id = fail_res.json()["support_action"]["id"]
    retry_res = client.post(f"/api/support-actions/{action_id}/retry", headers=csrf_headers)
    assert retry_res.status_code == 200
    assert retry_res.json()["status"] == "Open"
    assert retry_res.json()["sync_error"] is None
    assert retry_res.json()["retry_count"] == 1


def test_demo_session_isolation_end_to_end_and_reset(
    auth_client: tuple[TestClient, dict[str, str]],
):
    client, csrf_headers = auth_client
    s1 = client.post("/api/demo/session").json()["session_token"]
    s2 = client.post("/api/demo/session").json()["session_token"]
    assert s1 != s2

    run_res = client.post(
        "/api/demo/run",
        headers={"X-Demo-Session": s1},
        json={"scenario_id": "repeated_requests"},
    )
    assert run_res.status_code == 200
    assert run_res.json()["alert_generated"] is True
    demo_alert_id = run_res.json()["alert"]["id"]

    cross_access = client.get(
        f"/api/alerts/{demo_alert_id}",
        headers={"X-Demo-Session": s2},
    )
    assert cross_access.status_code == 404

    app_res = client.post(
        f"/api/alerts/{demo_alert_id}/approve",
        headers={**csrf_headers, "X-Demo-Session": s1},
        json={"coordinator_notes": "Demo approval"},
    )
    assert app_res.status_code == 200
    action_id = app_res.json()["support_action"]["id"]

    client.post(
        f"/api/support-actions/{action_id}/sync",
        headers={**csrf_headers, "X-Demo-Session": s1},
        json={"follow_up_notes": "Demo synced"},
    )

    dash = client.get("/api/dashboard", headers={"X-Demo-Session": s1})
    assert dash.status_code == 200
    assert dash.json()["approved_alerts"] == 1

    impact = client.get("/api/impact", headers={"X-Demo-Session": s1})
    assert impact.status_code == 200
    assert impact.json()["simulated"] is True
    assert impact.json()["coordinator_approved_actions"] == 1

    reset_res = client.post("/api/demo/reset", headers={"X-Demo-Session": s1})
    assert reset_res.status_code == 200
    assert reset_res.json()["status"] == "reset_complete"

    dash_after = client.get("/api/dashboard", headers={"X-Demo-Session": s1})
    assert dash_after.json()["approved_alerts"] == 0


def test_demo_session_datetime_cleanup_expired_and_invalid_headers(
    auth_client: tuple[TestClient, dict[str, str]],
):
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import select
    from backend.models import DemoSession
    from backend.services.demo_service import cleanup_expired_sessions

    client, _ = auth_client
    r1 = client.post("/api/demo/session")
    r2 = client.post("/api/demo/session")
    assert r1.status_code == 200
    assert r2.status_code == 200

    db = TestingSessionLocal()
    try:
        expired_token = "expired-test-token-123"
        expired_session = DemoSession(
            session_token=expired_token,
            is_active=True,
            created_at=datetime.now(timezone.utc) - timedelta(hours=4),
            expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
        db.add(expired_session)
        db.commit()

        loaded = db.execute(
            select(DemoSession).where(DemoSession.session_token == expired_token)
        ).scalar_one()
        assert loaded.expires_at.tzinfo is not None

        cleaned = cleanup_expired_sessions(db)
        assert cleaned >= 1
    finally:
        db.close()

    assert client.post("/api/demo/run", json={"scenario_id": "normal"}).status_code == 401
    assert client.post("/api/demo/reset").status_code == 401
    assert (
        client.post(
            "/api/demo/run",
            headers={"X-Demo-Session": "nonexistent-token"},
            json={"scenario_id": "normal"},
        ).status_code
        == 401
    )

    db = TestingSessionLocal()
    try:
        exp_token_2 = "expired-api-token-456"
        db.add(
            DemoSession(
                session_token=exp_token_2,
                is_active=True,
                created_at=datetime.now(timezone.utc) - timedelta(hours=3),
                expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
            )
        )
        db.commit()
    finally:
        db.close()

    exp_res = client.post(
        "/api/demo/run",
        headers={"X-Demo-Session": "expired-api-token-456"},
        json={"scenario_id": "normal"},
    )
    assert exp_res.status_code == 401

    openapi = client.get("/openapi.json").json()
    run_params = openapi["paths"]["/api/demo/run"]["post"]["parameters"]
    assert any(p["in"] == "header" and p["name"] == "X-Demo-Session" for p in run_params)
    reset_params = openapi["paths"]["/api/demo/reset"]["post"]["parameters"]
    assert any(p["in"] == "header" and p["name"] == "X-Demo-Session" for p in reset_params)


def test_isolation_postgres_ddl_compatibility_and_idempotent_seeding():
    from sqlalchemy import func, select
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable
    from backend.config import get_settings
    from backend.models import EarlyWarningAlert, Student

    assert get_settings().is_postgres is False

    pg_dialect = postgresql.dialect()
    compiled_tables = []
    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=pg_dialect))
        assert table.name in ddl
        compiled_tables.append(table.name)
    assert "early_warning_alerts" in compiled_tables
    assert "demo_sessions" in compiled_tables
    assert "coordinator_users" in compiled_tables
    assert "coordinator_sessions" in compiled_tables

    db = TestingSessionLocal()
    try:
        before_students = db.execute(select(func.count(Student.id))).scalar_one()
        before_alerts = db.execute(select(func.count(EarlyWarningAlert.id))).scalar_one()

        seeded_s, seeded_a = seed_cohort_for_session(db, demo_session_id=None, num_students=12, seed=42)
        assert seeded_s == 0
        assert seeded_a == before_alerts

        after_students = db.execute(select(func.count(Student.id))).scalar_one()
        after_alerts = db.execute(select(func.count(EarlyWarningAlert.id))).scalar_one()
        assert after_students == before_students
        assert after_alerts == before_alerts
    finally:
        db.close()


def test_proactive_8wk_history_serialized_through_api(
    auth_client: tuple[TestClient, dict[str, str]],
):
    client, _ = auth_client
    students = client.get("/api/students").json()["items"]
    detail = client.get(f"/api/students/{students[0]['student_id']}").json()
    weekly = detail["engagement_history"].get("weekly_observations")
    assert isinstance(weekly, list)
    assert len(weekly) == 8

    token = client.post("/api/demo/session").json()["session_token"]
    run_res = client.post(
        "/api/demo/run",
        headers={"X-Demo-Session": token},
        json={"scenario_id": "sustained_engagement_decline"},
    )
    assert run_res.status_code == 200
    body = run_res.json()
    assert body["alert_generated"] is True
    assert body["alert"]["human_review_status"] == "pending_coordinator_review"
    assert "historical_engagement_analysis" in body["alert"]["student_reported_facts"]


def test_historical_seed_support_actions_exposed_and_distinguishable_via_api(
    auth_client: tuple[TestClient, dict[str, str]],
):
    from backend.data.update_synthetic_dataset import update_baseline_synthetic_dataset

    client, csrf_headers = auth_client
    db = TestingSessionLocal()
    try:
        update_baseline_synthetic_dataset(db, num_students=100, seed=42, dry_run=False)
    finally:
        db.close()

    actions_res = client.get("/api/support-actions")
    assert actions_res.status_code == 200
    items = actions_res.json()["items"]
    assert len(items) == 25
    assert all(a["mode"] == "historical_seed" for a in items)
    assert all(a["simulated"] is True for a in items)
    assert all(a["servicenow_task_id"] is None for a in items)
    assert all("[Seeded Synthetic History" in (a["follow_up_notes"] or "") for a in items)

    first_id = items[0]["id"]
    detail_res = client.get(f"/api/support-actions/{first_id}")
    assert detail_res.status_code == 200
    assert detail_res.json()["mode"] == "historical_seed"

    sync_res = client.post(f"/api/support-actions/{first_id}/sync", headers=csrf_headers)
    assert sync_res.status_code == 409

    dash = client.get("/api/dashboard").json()
    assert dash["active_support_actions"] == 9
    assert dash["completed_support_actions"] == 16
