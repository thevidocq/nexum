"""Stalled ownership: owner_active_at on alarms, stalled thresholds on tenants.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-22 09:20:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0035'
down_revision: str | None = '0034'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("alarms", sa.Column("owner_active_at", sa.DateTime(timezone=True), nullable=True))
    # Backfill: owned alarms count as last active when acknowledged (else their creation).
    op.execute("UPDATE alarms SET owner_active_at = COALESCE(acknowledged_at, created_at) WHERE owner_id IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_alarms_stalled ON alarms (tenant_id, owner_active_at)")
    op.add_column("tenants", sa.Column("stalled_warn_hours", sa.Integer(), nullable=False, server_default="4"))
    op.add_column("tenants", sa.Column("stalled_release_hours", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("tenants", "stalled_release_hours")
    op.drop_column("tenants", "stalled_warn_hours")
    op.execute("DROP INDEX IF EXISTS ix_alarms_stalled")
    op.drop_column("alarms", "owner_active_at")
