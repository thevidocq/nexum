"""Alarms: an index for the queue's time range (when the source detected the alarm, else when it arrived).

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-21 18:30:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = '0034'
down_revision: str | None = '0033'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE INDEX IF NOT EXISTS ix_alarms_detected ON alarms (tenant_id, coalesce(source_created_at, created_at))")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_alarms_detected")
