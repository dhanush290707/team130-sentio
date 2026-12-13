"""Coordinator authentication, Argon2id hashing, session & CSRF management."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.config import get_settings
from backend.models import ActivityLog, CoordinatorSession, CoordinatorUser
from backend.services.serializers import record_activity

_PASSWORD_HASHER = PasswordHasher(type=Type.ID)
# Precomputed dummy hash for constant-time rejection when username is unknown
_DUMMY_HASH = _PASSWORD_HASHER.hash("sentio-timing-normalization-placeholder")

_LOGIN_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)


def reset_login_rate_limits() -> None:
    """Clear in-memory login rate-limit buckets (used by tests)."""
    _LOGIN_ATTEMPTS.clear()


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    if not plain_password or len(plain_password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return bool(_PASSWORD_HASHER.verify(password_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError):
        return False


def hash_session_token(raw_token: str) -> str:
    """Return SHA-256 hex digest so raw cookie tokens are never persisted in DB."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _enforce_login_rate_limit(client_ip: str, username: str) -> None:
    settings = get_settings()
    now = time.monotonic()
    window = float(settings.login_rate_limit_window_seconds)
    limit = settings.login_rate_limit_attempts

    for key in (f"ip:{client_ip}", f"user:{username.lower()}"):
        bucket = _LOGIN_ATTEMPTS[key]
        while bucket and (now - bucket[0]) > window:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many login attempts. Please wait before trying again.",
            )


def _record_failed_login(client_ip: str, username: str) -> None:
    now = time.monotonic()
    _LOGIN_ATTEMPTS[f"ip:{client_ip}"].append(now)
    _LOGIN_ATTEMPTS[f"user:{username.lower()}"].append(now)


def authenticate_coordinator(
    db: Session,
    username: str,
    password: str,
    client_ip: str = "unknown",
) -> tuple[CoordinatorUser, CoordinatorSession, str]:
    """Authenticate a coordinator/reviewer and issue an expiring server-side session."""
    clean_username = username.strip()
    _enforce_login_rate_limit(client_ip, clean_username)

    user = db.execute(
        select(CoordinatorUser).where(CoordinatorUser.username == clean_username)
    ).scalar_one_or_none()

    if user is None or not user.is_active:
        # Run dummy verify to mitigate user-enumeration timing differences
        verify_password(password, _DUMMY_HASH)
        _record_failed_login(client_ip, clean_username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    if not verify_password(password, user.password_hash):
        _record_failed_login(client_ip, clean_username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    settings = get_settings()
    now = datetime.now(timezone.utc)
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)

    session = CoordinatorSession(
        user_id=user.id,
        token_hash=hash_session_token(raw_token),
        csrf_token=csrf_token,
        is_revoked=False,
        created_at=now,
        expires_at=now + timedelta(minutes=settings.session_ttl_minutes),
    )
    user.last_login_at = now
    db.add(session)
    record_activity(
        db,
        entity_type="auth",
        entity_id=user.username,
        action="coordinator_logged_in",
        actor=user.username,
        details={"role": user.role},
        demo_session_id=None,
    )
    db.commit()
    db.refresh(session)
    db.refresh(user)
    return user, session, raw_token


def validate_coordinator_session(db: Session, raw_token: str | None) -> CoordinatorSession:
    """Validate an HTTP-only session cookie token."""
    if not raw_token or not raw_token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    token_digest = hash_session_token(raw_token.strip())
    session = db.execute(
        select(CoordinatorSession)
        .options(joinedload(CoordinatorSession.user))
        .where(CoordinatorSession.token_hash == token_digest)
    ).scalar_one_or_none()

    if session is None or session.is_revoked or session.user is None or not session.user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked session.",
        )

    if _ensure_utc(session.expires_at) <= datetime.now(timezone.utc):
        session.is_revoked = True
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please log in again.",
        )

    return session


def verify_csrf_token(session: CoordinatorSession, provided_csrf: str | None) -> None:
    """Enforce per-session CSRF token validation on state-changing requests."""
    if not provided_csrf or not hmac.compare_digest(session.csrf_token, provided_csrf.strip()):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed.",
        )


def revoke_coordinator_session(db: Session, session: CoordinatorSession) -> None:
    """Revoke an active coordinator session on logout."""
    now = datetime.now(timezone.utc)
    session.is_revoked = True
    session.revoked_at = now
    db.add(
        ActivityLog(
            demo_session_id=None,
            entity_type="auth",
            entity_id=session.user.username,
            action="coordinator_logged_out",
            actor=session.user.username,
            details={"role": session.user.role},
        )
    )
    db.commit()


def provision_coordinator_account(
    db: Session,
    username: str,
    display_name: str,
    password: str | None = None,
    role: str = "coordinator",
    is_active: bool = True,
) -> CoordinatorUser:
    """Create or update a preconfigured coordinator/reviewer account securely."""
    clean_user = username.strip()
    if role not in {"coordinator", "reviewer"}:
        raise ValueError("role must be 'coordinator' or 'reviewer'.")

    existing = db.execute(
        select(CoordinatorUser).where(CoordinatorUser.username == clean_user)
    ).scalar_one_or_none()

    if existing is None:
        if not password:
            raise ValueError("Password is required when creating a new account.")
        user = CoordinatorUser(
            username=clean_user,
            display_name=display_name.strip(),
            role=role,
            password_hash=hash_password(password),
            is_active=is_active,
        )
        db.add(user)
    else:
        existing.display_name = display_name.strip()
        existing.role = role
        existing.is_active = is_active
        if password:
            existing.password_hash = hash_password(password)
        user = existing

    db.commit()
    db.refresh(user)
    return user
