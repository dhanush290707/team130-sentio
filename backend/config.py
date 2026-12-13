"""Centralized Pydantic Settings configuration for the Sentio backend."""

from __future__ import annotations

from functools import lru_cache
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Sentio — Early Warning System API"
    app_version: str = "0.1.0"
    environment: str = "development"
    log_level: str = "INFO"

    # Database
    database_url: str = ""
    db_pool_size: int = 5
    db_max_overflow: int = 10

    # CORS (restricted to configured frontend origins)
    cors_origins: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # AI / NVIDIA NIM (read by AI modules from env, declared here for visibility)
    nvidia_api_key: str = ""
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    nvidia_model: str = "nvidia/nemotron-3.5-lightning-30b-a3b"

    # ServiceNow (strictly controlled via trusted backend env; public demos always mock)
    servicenow_mode: str = "mock"
    allow_live_servicenow: bool = False

    # Demo & Security
    demo_session_ttl_minutes: int = 120
    rate_limit_requests_per_minute: int = 120
    enable_demo_endpoints: bool | None = None

    # Coordinator Authentication, Cookies & CSRF
    session_cookie_name: str = "sentio_session"
    csrf_cookie_name: str = "sentio_csrf"
    csrf_header_name: str = "X-CSRF-Token"
    session_ttl_minutes: int = 480
    cookie_secure: bool | None = None
    cookie_samesite: str = "lax"
    login_rate_limit_attempts: int = 5
    login_rate_limit_window_seconds: int = 300

    @property
    def effective_cookie_secure(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.environment.strip().lower() == "production"

    @property
    def effective_cookie_samesite(self) -> str:
        val = self.cookie_samesite.strip().lower()
        return val if val in {"lax", "strict", "none"} else "lax"

    @property
    def demo_endpoints_enabled(self) -> bool:
        if self.enable_demo_endpoints is not None:
            return self.enable_demo_endpoints
        return self.environment.strip().lower() != "production"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> List[str]:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return ["http://localhost:5173"]

    @property
    def sqlalchemy_database_url(self) -> str:
        """Return normalized SQLAlchemy 2 URL (Psycopg 3 for Postgres, SQLite fallback if unset)."""
        raw = self.database_url.strip()
        if not raw:
            return "sqlite:///./backend/data/sentio_local.db"
        if raw.startswith("postgres://"):
            return raw.replace("postgres://", "postgresql+psycopg://", 1)
        if raw.startswith("postgresql://") and "+psycopg" not in raw:
            return raw.replace("postgresql://", "postgresql+psycopg://", 1)
        return raw

    @property
    def is_postgres(self) -> bool:
        return self.sqlalchemy_database_url.startswith("postgresql")

    @property
    def trusted_servicenow_mode(self) -> str:
        """Live mode is allowed only when explicitly enabled in trusted backend config."""
        if self.servicenow_mode.strip().lower() == "live" and self.allow_live_servicenow:
            return "live"
        return "mock"


@lru_cache
def get_settings() -> Settings:
    """Return cached application Settings instance."""
    return Settings()
