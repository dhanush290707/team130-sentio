"""add_coordinator_auth

Revision ID: 2b4d9e8a1c3f
Revises: 1a92877f5b61
Create Date: 2026-12-13 23:00:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "2b4d9e8a1c3f"
down_revision = "1a92877f5b61"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "coordinator_users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("username", sa.String(length=80), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=40), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_coordinator_users_username", "coordinator_users", ["username"], unique=True
    )

    op.create_table(
        "coordinator_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token", sa.String(length=64), nullable=False),
        sa.Column("is_revoked", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["coordinator_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_coordinator_sessions_expires_at", "coordinator_sessions", ["expires_at"], unique=False
    )
    op.create_index(
        "ix_coordinator_sessions_token_hash", "coordinator_sessions", ["token_hash"], unique=True
    )
    op.create_index(
        "ix_coordinator_sessions_user_id", "coordinator_sessions", ["user_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_coordinator_sessions_user_id", table_name="coordinator_sessions")
    op.drop_index("ix_coordinator_sessions_token_hash", table_name="coordinator_sessions")
    op.drop_index("ix_coordinator_sessions_expires_at", table_name="coordinator_sessions")
    op.drop_table("coordinator_sessions")
    op.drop_index("ix_coordinator_users_username", table_name="coordinator_users")
    op.drop_table("coordinator_users")
