"""Shared FastAPI route dependencies for database and demo session scoping."""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import DemoSession
from backend.services.demo_service import validate_demo_session


def get_optional_demo_session_id(
    x_demo_session: str | None = Header(
        default=None,
        alias="X-Demo-Session",
        description="Optional demo session token from POST /api/demo/session for isolated Try Demo mode.",
    ),
    db: Session = Depends(get_db),
) -> str | None:
    """Return validated DemoSession.id if X-Demo-Session header is present, else None."""
    if not x_demo_session or not x_demo_session.strip():
        return None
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
    """Require a valid, non-expired X-Demo-Session header."""
    if not x_demo_session or not x_demo_session.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-Demo-Session header is required.",
        )
    return validate_demo_session(db, x_demo_session)
