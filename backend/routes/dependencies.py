"""Shared FastAPI route dependencies for authentication, CSRF, and demo scoping."""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import get_db
from backend.models import CoordinatorSession, CoordinatorUser, DemoSession
from backend.services.auth_service import validate_coordinator_session, verify_csrf_token
from backend.services.demo_service import validate_demo_session


def get_current_session(
    request: Request,
    db: Session = Depends(get_db),
) -> CoordinatorSession:
    """Authenticate request strictly via HTTP-only server-side session cookie."""
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)
    return validate_coordinator_session(db, raw_token)


def get_current_coordinator(
    session: CoordinatorSession = Depends(get_current_session),
) -> CoordinatorUser:
    """Return the authenticated CoordinatorUser for read endpoints."""
    return session.user


def require_csrf_session(
    x_csrf_token: str | None = Header(
        default=None,
        alias="X-CSRF-Token",
        description="CSRF token returned by POST /api/auth/login or GET /api/auth/me.",
    ),
    session: CoordinatorSession = Depends(get_current_session),
) -> CoordinatorSession:
    """Authenticate session AND enforce X-CSRF-Token header on state-changing endpoints."""
    verify_csrf_token(session, x_csrf_token)
    return session


def require_csrf_coordinator(
    session: CoordinatorSession = Depends(require_csrf_session),
) -> CoordinatorUser:
    """Return authenticated CoordinatorUser after CSRF validation and coordinator role check."""
    if session.user.role != "coordinator":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Coordinator role is required for support decisions and ServiceNow actions.",
        )
    return session.user


def require_demo_endpoints_enabled() -> None:
    """Disable demonstration endpoints in production environments."""
    if not get_settings().demo_endpoints_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demonstration endpoints are disabled in production.",
        )


def get_optional_demo_session_id(
    x_demo_session: str | None = Header(
        default=None,
        alias="X-Demo-Session",
        description="Optional demo session token from POST /api/demo/session (non-production only).",
    ),
    db: Session = Depends(get_db),
) -> str | None:
    """Return validated DemoSession.id if X-Demo-Session is provided and demo mode is enabled."""
    if not x_demo_session or not x_demo_session.strip():
        return None
    if not get_settings().demo_endpoints_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo session scoping is disabled in production.",
        )
    session = validate_demo_session(db, x_demo_session)
    return session.id


def require_demo_session(
    x_demo_session: str | None = Header(
        default=None,
        alias="X-Demo-Session",
        description="Required demo session token from POST /api/demo/session.",
    ),
    db: Session = Depends(get_db),
) -> DemoSession:
    """Require demo endpoints enabled and a valid, non-expired X-Demo-Session header."""
    require_demo_endpoints_enabled()
    if not x_demo_session or not x_demo_session.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-Demo-Session header is required.",
        )
    return validate_demo_session(db, x_demo_session)
