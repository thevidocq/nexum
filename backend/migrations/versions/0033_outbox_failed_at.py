"""Outbox: when an item went to the dead letter (failed_at), and an index by integration (System status).

A resent item keeps its creation time, so failures are dated by failed_at, not created_at.

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-20 22:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0033'
down_revision: str | None = '0032'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('outbox', sa.Column('failed_at', sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE outbox SET failed_at = created_at WHERE status = 'dead'")
    op.create_index('ix_outbox_integration', 'outbox', ['integration_id', 'status'])


def downgrade() -> None:
    op.drop_index('ix_outbox_integration', table_name='outbox')
    op.drop_column('outbox', 'failed_at')
