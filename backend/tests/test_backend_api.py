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


def test_support_actions_pagination_and_no_n_plus_one_queries(
    auth_client: tuple[TestClient, dict[str, str]],
):
    from sqlalchemy import event
    from backend.data.update_synthetic_dataset import update_baseline_synthetic_dataset

    client, _ = auth_client
    db = TestingSessionLocal()
    try:
        update_baseline_synthetic_dataset(db, num_students=100, seed=42, dry_run=False)
    finally:
        db.close()

    queries: list[str] = []

    def _capture(conn, cursor, statement, parameters, context, executemany):
        queries.append(statement)

    event.listen(TEST_ENGINE, "before_cursor_execute", _capture)
    try:
        full_res = client.get("/api/support-actions")
        assert full_res.status_code == 200
        full_body = full_res.json()
        assert full_body["total"] == 25
        assert len(full_body["items"]) == 25
        # Session auth check (1) + single data query (1), zero N+1 student queries
        select_queries = [q for q in queries if "support_actions" in q.lower()]
        assert len(select_queries) == 1

        queries.clear()
        page1 = client.get("/api/support-actions?limit=5&offset=0").json()
        page2 = client.get("/api/support-actions?limit=5&offset=5").json()
        page_end = client.get("/api/support-actions?limit=5&offset=25").json()
        assert page1["total"] == 25 and len(page1["items"]) == 5
        assert page2["total"] == 25 and len(page2["items"]) == 5
        assert page_end["total"] == 25 and len(page_end["items"]) == 0
        ids1 = {a["id"] for a in page1["items"]}
        ids2 = {a["id"] for a in page2["items"]}
        assert ids1.isdisjoint(ids2)
    finally:
        event.remove(TEST_ENGINE, "before_cursor_execute", _capture)


def test_dashboard_sql_aggregation_query_count(
    auth_client: tuple[TestClient, dict[str, str]],
):
    from sqlalchemy import event
    from backend.data.update_synthetic_dataset import update_baseline_synthetic_dataset

    client, _ = auth_client
    db = TestingSessionLocal()
    try:
        update_baseline_synthetic_dataset(db, num_students=100, seed=42, dry_run=False)
    finally:
        db.close()

    queries: list[str] = []

    def _capture(conn, cursor, statement, parameters, context, executemany):
        queries.append(statement)

    event.listen(TEST_ENGINE, "before_cursor_execute", _capture)
    try:
        res = client.get("/api/dashboard")
        assert res.status_code == 200
        body = res.json()
        assert body["total_students"] == 100
        assert body["active_support_actions"] == 9
        assert body["completed_support_actions"] == 16
        assert sum(body["department_distribution"].values()) == 100
        # Excluding coordinator session validation query, dashboard uses 2 SQL queries
        non_auth_queries = [q for q in queries if "coordinator_sessions" not in q.lower()]
        assert len(non_auth_queries) == 2
    finally:
        event.remove(TEST_ENGINE, "before_cursor_execute", _capture)


def test_alerts_semantic_priority_sorting_pagination_and_signal_source(
    auth_client: tuple[TestClient, dict[str, str]],
):
    from datetime import datetime, timedelta, timezone
    from backend.models import EarlyWarningAlert, Student
    from backend.services.serializers import classify_signal_source

    client, _ = auth_client
    assert classify_signal_source([{"rule_id": "RULE_UNRESOLVED_REQUESTS"}]) == "support_request"
    assert classify_signal_source([{"rule_id": "RULE_CONSENT_ENGAGEMENT_CHANGE"}]) == "engagement_observation"
    assert (
        classify_signal_source(
            [{"rule_id": "RULE_UNRESOLVED_REQUESTS"}, {"rule_id": "RULE_CONSENT_ENGAGEMENT_CHANGE"}]
        )
        == "mixed"
    )
    assert classify_signal_source([]) == "unclassified"

    db = TestingSessionLocal()
    try:
        student = db.query(Student).first()
        assert student is not None
        now = datetime.now(timezone.utc)
        synthetic_alerts = [
            EarlyWarningAlert(
                alert_code="ALT-TEST-LOW",
                student_pk=student.id,
                alert_title="Low test",
                concise_summary="Low engagement test",
                operational_priority="low",
                human_review_status="pending_coordinator_review",
                triggered_rules=[{"rule_id": "RULE_CONSENT_ENGAGEMENT_CHANGE"}],
                created_at=now - timedelta(hours=3),
            ),
            EarlyWarningAlert(
                alert_code="ALT-TEST-MED",
                student_pk=student.id,
                alert_title="Med test",
                concise_summary="Medium request test",
                operational_priority="medium",
                human_review_status="pending_coordinator_review",
                triggered_rules=[{"rule_id": "RULE_ASSISTANCE_DELAY"}],
                created_at=now - timedelta(hours=2),
            ),
            EarlyWarningAlert(
                alert_code="ALT-TEST-HIGH-NEWER",
                student_pk=student.id,
                alert_title="High newer",
                concise_summary="Mixed rule test",
                operational_priority="high",
                human_review_status="pending_coordinator_review",
                triggered_rules=[
                    {"rule_id": "RULE_UNRESOLVED_REQUESTS"},
                    {"rule_id": "RULE_CONSENT_ENGAGEMENT_CHANGE"},
                ],
                created_at=now - timedelta(minutes=10),
            ),
            EarlyWarningAlert(
                alert_code="ALT-TEST-NONE",
                student_pk=student.id,
                alert_title="None test",
                concise_summary="No rule test",
                operational_priority="none",
                human_review_status="pending_coordinator_review",
                triggered_rules=[],
                created_at=now - timedelta(hours=4),
            ),
        ]
        db.add_all(synthetic_alerts)
        db.commit()
    finally:
        db.close()

    res_desc = client.get(
        "/api/alerts?status=pending_coordinator_review&sort_by=operational_priority&sort_order=desc&limit=50"
    )
    assert res_desc.status_code == 200
    items_desc = res_desc.json()["items"]
    ranks = {"high": 0, "medium": 1, "low": 2, "none": 3}
    prio_seq = [ranks[i["operational_priority"]] for i in items_desc]
    assert prio_seq == sorted(prio_seq)
    assert items_desc[-1]["operational_priority"] == "none"

    by_code = {i["alert_code"]: i for i in items_desc}
    assert by_code["ALT-TEST-LOW"]["signal_source"] == "engagement_observation"
    assert by_code["ALT-TEST-MED"]["signal_source"] == "support_request"
    assert by_code["ALT-TEST-HIGH-NEWER"]["signal_source"] == "mixed"
    assert by_code["ALT-TEST-NONE"]["signal_source"] == "unclassified"

    # Server sorts BEFORE slicing limit=2, while returning full total across matching alerts
    top2 = client.get(
        "/api/alerts?status=pending_coordinator_review&sort_by=operational_priority&sort_order=desc&limit=2&offset=0"
    ).json()
    assert len(top2["items"]) == 2
    assert top2["total"] == res_desc.json()["total"]
    assert all(i["operational_priority"] == "high" for i in top2["items"])


def test_priority_override_audit_servicenow_propagation_and_activity_endpoint(
    auth_client: tuple[TestClient, dict[str, str]],
):
    client, csrf_headers = auth_client
    alerts = client.get("/api/alerts?status=pending_coordinator_review").json()["items"]
    alert = alerts[0]
    alert_id = alert["id"]
    orig_priority = alert["operational_priority"]
    orig_mode = alert["ai_inference_mode"]
    new_priority = "medium" if orig_priority != "medium" else "high"

    # Priority override without documented reason must fail 422
    no_reason = client.patch(
        f"/api/alerts/{alert_id}/recommendation",
        headers=csrf_headers,
        json={"operational_priority": new_priority},
    )
    assert no_reason.status_code == 422

    # Priority override with valid reason succeeds, preserves provenance, logs audit
    ok_patch = client.patch(
        f"/api/alerts/{alert_id}/recommendation",
        headers=csrf_headers,
        json={
            "operational_priority": new_priority,
            "priority_change_reason": "Student also emailed department head requesting urgent exam extension.",
            "suggested_department": "Academic Advising",
        },
    )
    assert ok_patch.status_code == 200
    assert ok_patch.json()["operational_priority"] == new_priority
    assert ok_patch.json()["llm_mode"] == orig_mode
    assert ok_patch.json()["modified_by_coordinator"] is True

    # Approve and verify ServiceNow support task receives overridden priority
    app_res = client.post(
        f"/api/alerts/{alert_id}/approve",
        headers=csrf_headers,
        json={"coordinator_notes": "Approved with priority override."},
    )
    assert app_res.status_code == 200
    assert app_res.json()["alert"]["operational_priority"] == new_priority
    assert app_res.json()["alert"]["ai_inference_mode"] == orig_mode
    assert app_res.json()["support_action"]["operational_priority"] == new_priority

    # Already-reviewed alert must reject further priority overrides (409)
    already_reviewed = client.patch(
        f"/api/alerts/{alert_id}/recommendation",
        headers=csrf_headers,
        json={"operational_priority": "low", "priority_change_reason": "Too late"},
    )
    assert already_reviewed.status_code == 409

    # Record-specific activity endpoint retrieves priority_overridden, recommendation_modified,
    # alert_approved, servicenow_task_created, and alert_generated
    act_res = client.get(f"/api/alerts/{alert_id}/activity?limit=10&offset=0")
    assert act_res.status_code == 200
    act_body = act_res.json()
    actions = {item["action"]: item for item in act_body["items"]}
    assert "priority_overridden" in actions
    ov = actions["priority_overridden"]
    assert ov["actor"] == "test_coord"
    assert ov["details"]["previous_priority"] == orig_priority
    assert ov["details"]["new_priority"] == new_priority
    assert "urgent exam extension" in ov["details"]["reason"]
    assert "alert_approved" in actions
    assert "servicenow_task_created" in actions

    # Verify pagination works on /activity
    page1 = client.get(f"/api/alerts/{alert_id}/activity?limit=2&offset=0").json()
    assert len(page1["items"]) == 2
    assert page1["total"] == act_body["total"]


def test_support_actions_server_side_queue_priority_department_and_search(
    auth_client: tuple[TestClient, dict[str, str]],
):
    from backend.data.update_synthetic_dataset import update_baseline_synthetic_dataset

    client, _ = auth_client
    db = TestingSessionLocal()
    try:
        update_baseline_synthetic_dataset(db, num_students=100, seed=42, dry_run=False)
    finally:
        db.close()

    active = client.get("/api/support-actions?queue=active&limit=5&offset=0").json()
    assert active["total"] == 9
    assert len(active["items"]) == 5
    assert all(a["status"] not in {"Resolved", "Closed Incomplete", "Closed Skipped"} for a in active["items"])

    closed = client.get("/api/support-actions?queue=closed&limit=10&offset=0").json()
    assert closed["total"] == 16
    assert all(a["status"] == "Resolved" for a in closed["items"])

    dept_filtered = client.get("/api/support-actions?queue=active&department=Financial%20Aid").json()
    assert dept_filtered["total"] >= 1
    assert all(a["assigned_department"] == "Financial Aid" for a in dept_filtered["items"])

    first_stu = active["items"][0]["student_id"]
    searched = client.get(f"/api/support-actions?queue=active&search={first_stu}").json()
    assert searched["total"] >= 1
    assert any(a["student_id"] == first_stu for a in searched["items"])


def test_backend_consent_enforcement_across_student_and_alert_endpoints(
    auth_client: tuple[TestClient, dict[str, str]],
):
    from sqlalchemy import select
    from backend.models import EarlyWarningAlert, Student

    client, _ = auth_client
    db = TestingSessionLocal()
    try:
        alert = db.execute(
            select(EarlyWarningAlert).where(EarlyWarningAlert.demo_session_id.is_(None))
        ).scalars().first()
        assert alert is not None
        student = db.get(Student, alert.student_pk)
        assert student is not None

        # Attach an engagement observation rule + timeline + ML features, then withdraw consent
        student.consent_engagement_tracking = False
        alert.triggered_rules = list(alert.triggered_rules or []) + [
            {
                "rule_id": "RULE_CONSENT_ENGAGEMENT_CHANGE",
                "reason": "Engagement drop test.",
                "supporting_observations": ["LMS logins dropped 40%"],
                "timestamps": ["2026-12-01T00:00:00+00:00"],
            }
        ]
        alert.relevant_activity_timeline = list(alert.relevant_activity_timeline or []) + [
            {
                "timestamp": "2026-12-01T00:00:00+00:00",
                "source": "Consent-Based Academic Engagement",
                "event": "LMS login declined",
            }
        ]
        alert.information_sources = ["Support Request History", "Consent-Based Academic Engagement"]
        alert.student_reported_facts = {
            "latest_feedback_text": "",
            "historical_engagement_analysis": {"sustained_decline": True, "lms_baseline": 18},
        }
        alert.ml_demonstration_results = {
            "model_name": "IsolationForest",
            "features_evaluated": {"engagement_drop_pct": 40.0, "attendance_rate_current": 0.65, "max_days_waiting": 12},
        }
        db.commit()
        stu_id = student.student_id
        alert_id = alert.id
    finally:
        db.close()

    stu_res = client.get(f"/api/students/{stu_id}")
    assert stu_res.status_code == 200
    eng_hist = stu_res.json()["engagement_history"]
    assert eng_hist["consent_granted"] is False
    assert eng_hist["weekly_observations"] == []
    assert "lms_logins_4wk_avg" not in eng_hist

    al_res = client.get(f"/api/alerts/{alert_id}")
    assert al_res.status_code == 200
    al_body = al_res.json()
    assert all(r["rule_id"] != "RULE_CONSENT_ENGAGEMENT_CHANGE" for r in al_body["triggered_rules"])
    assert "Consent-Based Academic Engagement" not in al_body["information_sources"]
    assert all("engagement" not in ev.get("source", "").lower() for ev in al_body["relevant_activity_timeline"])
    assert al_body["student_reported_facts"]["historical_engagement_analysis"]["consent_granted"] is False
    ml_feats = al_body["ml_demonstration_results"]["features_evaluated"]
    assert "engagement_drop_pct" not in ml_feats
    assert "attendance_rate_current" not in ml_feats


def test_impact_aggregates_and_provenance_consistency(
    auth_client: tuple[TestClient, dict[str, str]],
):
    client, csrf_headers = auth_client
    dash = client.get("/api/dashboard").json()
    impact = client.get("/api/impact")
    assert impact.status_code == 200
    body = impact.json()

    assert body["total_alerts_processed"] == dash["total_alerts"]
    assert body["reviewed_alerts"] == dash["approved_alerts"] + dash["dismissed_alerts"]
    assert body["review_status_distribution"]["pending_coordinator_review"] == dash["pending_reviews"]
    assert body["support_action_status_distribution"]["active"] == dash["active_support_actions"]
    assert body["support_action_status_distribution"]["completed"] == dash["completed_support_actions"]
    assert sum(body["ai_provenance_distribution"].values()) == dash["total_alerts"]
    assert sum(body["signal_source_distribution"].values()) == dash["total_alerts"]

    # Approve one alert and verify completion rate + action source increment deterministically
    alerts = client.get("/api/alerts?status=pending_coordinator_review").json()["items"]
    if alerts:
        approve_res = client.post(
            f"/api/alerts/{alerts[0]['id']}/approve",
            headers=csrf_headers,
            json={"coordinator_notes": "Insights aggregate verification."},
        )
        assert approve_res.status_code == 200

        updated_impact = client.get("/api/impact").json()
        assert updated_impact["reviewed_alerts"] == body["reviewed_alerts"] + 1
        assert updated_impact["review_completion_rate_pct"] > body["review_completion_rate_pct"]
        assert updated_impact["support_action_source_distribution"]["mock"] >= 1


def test_live_servicenow_workflow_e2e_mocked_http_and_demo_isolation(
    auth_client: tuple[TestClient, dict[str, str]],
    monkeypatch,
):
    from unittest.mock import MagicMock, patch
    import requests as req_lib
    from backend.config import get_settings
    from backend.main import _RATE_BUCKETS

    _RATE_BUCKETS.clear()

    monkeypatch.setenv("SERVICENOW_MODE", "live")
    monkeypatch.setenv("ALLOW_LIVE_SERVICENOW", "true")
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "https://example-secret-pdi.service-now.com")
    monkeypatch.setenv("SERVICENOW_USERNAME", "sentio_api_user")
    monkeypatch.setenv("SERVICENOW_PASSWORD", "test-only-placeholder")
    get_settings.cache_clear()

    try:
        client, csrf_headers = auth_client
        pending = client.get("/api/alerts?status=pending_coordinator_review").json()["items"]
        assert len(pending) >= 2
        live_alert_id = pending[0]["id"]
        retry_alert_id = pending[1]["id"]

        # 1. Override recommendation dept & priority
        patch_res = client.patch(
            f"/api/alerts/{live_alert_id}/recommendation",
            headers=csrf_headers,
            json={
                "suggested_department": "Academic Advising",
                "operational_priority": "high",
                "priority_change_reason": "Escalated for live ServiceNow routing check.",
            },
        )
        assert patch_res.status_code == 200

        # 2. Approve -> Live ServiceNow creation + subsequent async Flow Designer sync
        get_empty = MagicMock()
        get_empty.json.return_value = {"result": []}
        get_empty.raise_for_status.return_value = None

        post_created = MagicMock()
        post_created.status_code = 201
        post_created.json.return_value = {
            "result": {
                "number": "SNT0099001",
                "sys_id": "sn-sys-99001",
                "u_assigned_department": "Academic Advising",
                "u_operational_priority": "high",
                "u_correlation_id": "corr-99001",
                "state": "1",
            }
        }
        post_created.raise_for_status.return_value = None

        get_synced = MagicMock()
        get_synced.status_code = 200
        get_synced.json.return_value = {
            "result": [
                {
                    "number": "SNT0099001",
                    "sys_id": "sn-sys-99001",
                    "u_assigned_department": "Academic Advising",
                    "u_operational_priority": "high",
                    "u_follow_up_notes": "Routed to Academic Advising team.",
                    "state": "2",
                    "assignment_group": {"display_value": "Academic Advising", "value": "grp1"},
                }
            ]
        }
        get_synced.raise_for_status.return_value = None

        patch_notes = MagicMock()
        patch_notes.status_code = 200
        patch_notes.json.return_value = {"result": {"sys_id": "sn-sys-99001"}}
        patch_notes.raise_for_status.return_value = None

        with (
            patch("backend.integrations.servicenow.client.requests.get", side_effect=[get_empty, get_synced, get_synced]),
            patch("backend.integrations.servicenow.client.requests.post", return_value=post_created) as mock_post,
            patch("backend.integrations.servicenow.client.requests.patch", return_value=patch_notes),
        ):
            approve_res = client.post(
                f"/api/alerts/{live_alert_id}/approve",
                headers=csrf_headers,
                json={"coordinator_notes": "Live PDI verification."},
            )
            assert approve_res.status_code == 200
            action = approve_res.json()["support_action"]
            assert action["servicenow_task_id"] == "SNT0099001"
            assert action["servicenow_sys_id"] == "sn-sys-99001"
            assert action["mode"] == "live"
            assert action["simulated"] is False
            assert action["assigned_department"] == "Academic Advising"
            assert action["operational_priority"] == "high"

            sent_payload = mock_post.call_args.kwargs["json"]
            assert sent_payload["u_coordinator_approved"] is True
            assert sent_payload["u_assigned_department"] == "Academic Advising"
            assert sent_payload["u_operational_priority"] == "high"
            assert len(sent_payload["u_correlation_id"]) == 32

            sync_res = client.post(
                f"/api/support-actions/{action['id']}/sync",
                headers=csrf_headers,
                json={"follow_up_notes": "Routed to Academic Advising team."},
            )
            assert sync_res.status_code == 200
            synced = sync_res.json()
            assert synced["status"] == "In Progress"
            assert synced["mode"] == "live"
            assert synced["simulated"] is False

        impact = client.get("/api/impact").json()
        assert impact["support_action_source_distribution"]["live"] >= 1

        # 3. Demo session MUST remain strictly in mock mode even while live is enabled
        demo_sess = client.post("/api/demo/session")
        assert demo_sess.status_code == 200
        demo_tok = demo_sess.json()["session_token"]
        demo_pending = client.get(
            "/api/alerts?status=pending_coordinator_review",
            headers={"X-Demo-Session": demo_tok},
        ).json()["items"]
        if demo_pending:
            demo_app = client.post(
                f"/api/alerts/{demo_pending[0]['id']}/approve",
                headers={**csrf_headers, "X-Demo-Session": demo_tok},
                json={"coordinator_notes": "Demo isolation test."},
            )
            assert demo_app.status_code == 200
            assert demo_app.json()["support_action"]["mode"] == "mock"
            assert demo_app.json()["support_action"]["simulated"] is True

        # 4. Partial Timeout failure stores sanitized sync_error & retry recovers via correlation_id
        with (
            patch("backend.integrations.servicenow.client.requests.get", return_value=get_empty),
            patch(
                "backend.integrations.servicenow.client.requests.post",
                side_effect=req_lib.exceptions.Timeout("Timed out at https://example-secret-pdi.service-now.com/api"),
            ),
        ):
            fail_app = client.post(
                f"/api/alerts/{retry_alert_id}/approve",
                headers=csrf_headers,
                json={"coordinator_notes": "Timeout recovery check."},
            )
        assert fail_app.status_code == 200
        failed_action = fail_app.json()["support_action"]
        assert failed_action["status"] == "Failed"
        assert "example-secret-pdi.service-now.com" not in (failed_action["sync_error"] or "")

        recovered_row = MagicMock()
        recovered_row.json.return_value = {
            "result": [
                {
                    "number": "SNT0099002",
                    "sys_id": "sn-sys-99002",
                    "u_assigned_department": "Academic Advising",
                    "u_operational_priority": "low",
                    "state": "1",
                }
            ]
        }
        recovered_row.raise_for_status.return_value = None
        with (
            patch("backend.integrations.servicenow.client.requests.get", return_value=recovered_row),
            patch("backend.integrations.servicenow.client.requests.post") as mock_retry_post,
        ):
            retry_res = client.post(
                f"/api/support-actions/{failed_action['id']}/retry",
                headers=csrf_headers,
            )
        assert retry_res.status_code == 200
        assert retry_res.json()["servicenow_task_id"] == "SNT0099002"
        assert mock_retry_post.call_count == 0

        # 5. Unmatched /api/* returns JSON 404 cleanly even if frontend/dist is built
        bad_api = client.get("/api/does-not-exist")
        assert bad_api.status_code == 404

        # 6. Support actions include student_name & alert_code, and search matches ALT-code & SNT task number
        live_detail = client.get(f"/api/alerts/{live_alert_id}").json()
        live_code = live_detail["alert_code"]
        search_alerts = client.get(f"/api/alerts?search={live_code}").json()
        assert search_alerts["total"] >= 1
        assert any(it["alert_code"] == live_code for it in search_alerts["items"])

        search_actions_alt = client.get(f"/api/support-actions?search={live_code}").json()
        assert search_actions_alt["total"] >= 1
        matched_act = search_actions_alt["items"][0]
        assert matched_act["alert_code"] == live_code
        assert matched_act["student_name"]
        assert matched_act["servicenow_task_id"] == "SNT0099001"

        search_actions_snt = client.get("/api/support-actions?search=SNT0099001").json()
        assert search_actions_snt["total"] == 1
        assert search_actions_snt["items"][0]["student_name"]
    finally:
        get_settings.cache_clear()


