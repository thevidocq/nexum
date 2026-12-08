"""Analyses are a list, not versions: drop the version number, add an optional note.

An analysis is never changed (the application role may only insert and read, since 0002). The analyst adds a new
analysis; its note can say that it replaces an earlier one. The newest analysis is the current assessment.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-08 15:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0008'
down_revision: str | None = '0007'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('analyses', sa.Column('note', sa.Text(), nullable=True))
    op.drop_constraint('uq_analyses_alarm_id_version', 'analyses', type_='unique')
    op.drop_column('analyses', 'version')
    op.create_index('ix_analyses_alarm_id_created_at', 'analyses', ['alarm_id', 'created_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_analyses_alarm_id_created_at', table_name='analyses')
    op.add_column('analyses', sa.Column('version', sa.Integer(), nullable=True))
    op.execute("UPDATE analyses a SET version = n.rn FROM (SELECT id, row_number() OVER "
               "(PARTITION BY alarm_id ORDER BY created_at, id) AS rn FROM analyses) n WHERE a.id = n.id")
    op.alter_column('analyses', 'version', nullable=False)
    op.create_unique_constraint('uq_analyses_alarm_id_version', 'analyses', ['alarm_id', 'version'])
    op.drop_column('analyses', 'note')
