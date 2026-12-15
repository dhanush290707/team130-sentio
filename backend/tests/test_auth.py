"""Isolated automated tests for coordinator authentication, sessions, CSRF, and security."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.config import get_settings
from backend.models import ActivityLog, CoordinatorSession, SupportAction
from backend.services.auth_service import (
    hash_password,
    provision_coordinator_account,
    verify_password,
)
from backend.tests.test_backend_api import (  # noqa: F401
    TestingSessionLocal,
    _setup_test_db,
    auth_client,
    client,
)


def test_argon2id_password_hashing():
    pw_hash = hash_password("SecureCoordinatorPass!99")
    assert pw_hash.startswith("$argon2id$")
    assert verify_password("SecureCoordinatorPass!99", pw_hash) is True
    assert verify_password("WrongPassword", pw_hash) is False


def test_unauthenticated_access_rejected_and_demo_header_not_auth(client: TestClient):
    # Public health remains accessible
    assert client.get("/api/health").status_code == 200

    # Protected operational endpoints must reject unauthenticated requests
    protected_gets = [
        "/api/auth/me",
        "/api/dashboard",
        "/api/students",
        "/api/alerts",
        "/api/support-actions",
        "/api/impact",
    ]
    for path in protected_gets:
        assert client.get(path).status_code == 401

    # Client-supplied X-Demo-Session header MUST NOT bypass authentication
    demo_tok = client.post("/api/demo/session").json()["session_token"]
    assert client.get("/api/dashboard", headers={"X-Demo-Session": demo_tok}).status_code == 401
    assert client.get("/api/alerts", headers={"X-Demo-Session": demo_tok}).status_code == 401
    assert (
        client.post(
            "/api/alerts/nonexistent/approve",
            headers={"X-Demo-Session": demo_tok},
        ).status_code
        == 401
    )


def test_login_logout_session_expiration_and_no_servicenow_on_login(client: TestClient):
    # Bad password & nonexistent user both return generic 401
    bad_pw = client.post(
        "/api/auth/login",
        json={"username": "test_coord", "password": "WrongPassword123"},
    )
    bad_user = client.post(
        "/api/auth/login",
        json={"username": "does_not_exist", "password": "StrongTestPassword!123"},
    )
    assert bad_pw.status_code == 401
    assert bad_user.status_code == 401
    assert bad_pw.json()["detail"] == bad_user.json()["detail"] == "Invalid username or password."

    # Successful login sets HTTP-only cookie and does NOT create ServiceNow tasks
    ok = client.post(
        "/api/auth/login",
        json={"username": "test_coord", "password": "StrongTestPassword!123"},
    )
    assert ok.status_code == 200
    assert "sentio_session" in ok.cookies
    csrf_token = ok.json()["user"]["csrf_token"]

    db = TestingSessionLocal()
    try:
        assert db.execute(select(func.count(SupportAction.id))).scalar_one() == 0
    finally:
        db.close()

    # /api/auth/me succeeds when logged in
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "test_coord"

    # Logout without CSRF fails (403); with CSRF revokes session
    assert client.post("/api/auth/logout").status_code == 403
    out = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})
    assert out.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # Expired session is rejected
    client.post(
        "/api/auth/login",
        json={"username": "test_coord", "password": "StrongTestPassword!123"},
    )
    db = TestingSessionLocal()
    try:
        sess = db.execute(select(CoordinatorSession).where(CoordinatorSession.is_revoked.is_(False))).scalar_one()
        sess.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()
    assert client.get("/api/auth/me").status_code == 401


def test_csrf_protection_and_coordinator_identity_in_audit_logs(
    auth_client: tuple[TestClient, dict[str, str]],
):
    client, csrf_headers = auth_client
    alerts = client.get("/api/alerts?status=pending_coordinator_review").json()["items"]
    alert_id_1 = alerts[0]["id"]
    alert_id_2 = alerts[1]["id"]

    # Missing or invalid CSRF header must fail with 403
    assert (
        client.patch(
            f"/api/alerts/{alert_id_1}/recommendation",
            json={"suggested_department": "Academic Advising"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/alerts/{alert_id_1}/approve",
            headers={"X-CSRF-Token": "wrong-csrf-token"},
        ).status_code
        == 403
    )

    # Valid CSRF succeeds and records authenticated coordinator username in ActivityLog
    res_app = client.post(
        f"/api/alerts/{alert_id_1}/approve",
        headers=csrf_headers,
        json={"coordinator_notes": "Audited approval"},
    )
    assert res_app.status_code == 200

    res_dis = client.post(
        f"/api/alerts/{alert_id_2}/dismiss",
        headers=csrf_headers,
        json={"coordinator_notes": "Audited dismissal"},
    )
    assert res_dis.status_code == 200

    db = TestingSessionLocal()
    try:
        logs = db.execute(
            select(ActivityLog).where(
                ActivityLog.action.in_(["alert_approved", "alert_dismissed", "servicenow_task_created"])
            )
        ).scalars().all()
        assert len(logs) == 3
        assert all(log.actor == "test_coord" for log in logs)
    finally:
        db.close()


def test_login_rate_limiting_and_production_demo_restriction(client: TestClient, monkeypatch):
    # Exceed login rate limit (5 attempts)
    for _ in range(5):
        res = client.post(
            "/api/auth/login",
            json={"username": "test_coord", "password": "BadPassword!"},
        )
        assert res.status_code == 401

    rate_limited = client.post(
        "/api/auth/login",
        json={"username": "test_coord", "password": "StrongTestPassword!123"},
    )
    assert rate_limited.status_code == 429

    # Production environment defaults disable demo endpoints and enforce Secure cookies
    from backend.config import Settings

    prod_defaults = Settings(
        environment="production",
        cookie_secure=None,
        enable_demo_endpoints=None,
        _env_file=None,
    )
    assert prod_defaults.effective_cookie_secure is True
    assert prod_defaults.demo_endpoints_enabled is False

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ENABLE_DEMO_ENDPOINTS", "false")
    get_settings.cache_clear()
    try:
        assert get_settings().demo_endpoints_enabled is False
        assert client.post("/api/demo/session").status_code == 403
        assert client.get("/api/demo/scenarios").status_code == 403
    finally:
        monkeypatch.delenv("ENVIRONMENT", raising=False)
        monkeypatch.delenv("ENABLE_DEMO_ENDPOINTS", raising=False)
        get_settings.cache_clear()


def test_inactive_account_and_reviewer_role_provisioning(client: TestClient):
    db = TestingSessionLocal()
    try:
        rev = provision_coordinator_account(
            db,
            username="event_reviewer",
            display_name="ServiceNow Reviewer",
            password="ReviewerPassword!123",
            role="reviewer",
            is_active=True,
        )
        assert rev.role == "reviewer"
        provision_coordinator_account(
            db,
            username="disabled_user",
            display_name="Disabled User",
            password="DisabledPassword!123",
            role="coordinator",
            is_active=False,
        )
    finally:
        db.close()

    # Inactive user cannot log in
    assert (
        client.post(
            "/api/auth/login",
            json={"username": "disabled_user", "password": "DisabledPassword!123"},
        ).status_code
        == 401
    )

    # Reviewer logs in cleanly
    ok = client.post(
        "/api/auth/login",
        json={"username": "event_reviewer", "password": "ReviewerPassword!123"},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["role"] == "reviewer"
    rev_csrf = ok.json()["user"]["csrf_token"]

    # Reviewer can inspect read endpoints cleanly
    dash = client.get("/api/dashboard")
    assert dash.status_code == 200
    alerts = client.get("/api/alerts?status=pending_coordinator_review")
    assert alerts.status_code == 200
    assert client.get("/api/impact").status_code == 200

    # Reviewer CANNOT invoke state-changing coordinator or ServiceNow mutations even with valid CSRF
    if alerts.json()["items"]:
        target_id = alerts.json()["items"][0]["id"]
        headers = {"X-CSRF-Token": rev_csrf}
        assert (
            client.patch(
                f"/api/alerts/{target_id}/recommendation",
                headers=headers,
                json={"suggested_department": "Academic Advising"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/alerts/{target_id}/approve",
                headers=headers,
                json={"coordinator_notes": "Attempted reviewer approval"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/alerts/{target_id}/dismiss",
                headers=headers,
                json={"coordinator_notes": "Attempted reviewer dismissal"},
            ).status_code
            == 403
        )
        assert client.get("/api/support-actions").json()["total"] == 0

    # Reviewer can still log out cleanly with CSRF token
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": rev_csrf}).status_code == 200


def test_openapi_exposes_csrf_header_on_all_protected_mutating_endpoints(client: TestClient):
    openapi = client.get("/openapi.json").json()
    protected_mutating = [
        ("/api/auth/logout", "post"),
        ("/api/alerts/{alert_id}/recommendation", "patch"),
        ("/api/alerts/{alert_id}/approve", "post"),
        ("/api/alerts/{alert_id}/dismiss", "post"),
        ("/api/support-actions/{action_id}/sync", "post"),
        ("/api/support-actions/{action_id}/retry", "post"),
    ]
    for path, method in protected_mutating:
        params = openapi["paths"][path][method].get("parameters", [])
        assert any(
            p["in"] == "header" and p["name"] == "X-CSRF-Token" for p in params
        ), f"Missing X-CSRF-Token header in OpenAPI for {method.upper()} {path}"
