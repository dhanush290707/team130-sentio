"""Pytest configuration ensuring complete isolation from hosted Render PostgreSQL.

Forces an isolated in-memory SQLite URL before any backend module
imports settings or creates a SQLAlchemy engine.
"""

from __future__ import annotations

import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SERVICENOW_MODE"] = "mock"
os.environ["ALLOW_LIVE_SERVICENOW"] = "false"
