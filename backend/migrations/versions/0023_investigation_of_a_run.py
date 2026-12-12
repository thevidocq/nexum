"""One investigation, several runs: each investigation run records the investigation it belongs to (its first run).
A follow-up continues the investigation; starting again begins a new one. Existing runs: a follow-up belongs to the
latest run before it that was not a follow-up.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-12 18:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0023'
down_revision: str | None = '0022'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('ai_runs', sa.Column('investigation_id', sa.UUID(), nullable=True))
    op.create_foreign_key(op.f('fk_ai_runs_investigation_id_ai_runs'), 'ai_runs', 'ai_runs', ['investigation_id'],
                          ['id'], ondelete='CASCADE')
    op.create_index(op.f('ix_ai_runs_investigation_id'), 'ai_runs', ['investigation_id'])
    op.execute("""
        UPDATE ai_runs r SET investigation_id = COALESCE((
            SELECT f.id FROM ai_runs f
            WHERE f.alarm_id = r.alarm_id AND f.kind = 'investigation' AND f.question IS NULL
              AND f.created_at <= r.created_at
            ORDER BY f.created_at DESC LIMIT 1), r.id)
        WHERE r.kind = 'investigation'""")
    op.create_check_constraint('investigation', 'ai_runs', "kind <> 'investigation' OR investigation_id IS NOT NULL")


def downgrade() -> None:
    op.drop_constraint(op.f('ck_ai_runs_investigation'), 'ai_runs', type_='check')
    op.drop_index(op.f('ix_ai_runs_investigation_id'), table_name='ai_runs')
    op.drop_constraint(op.f('fk_ai_runs_investigation_id_ai_runs'), 'ai_runs', type_='foreignkey')
    op.drop_column('ai_runs', 'investigation_id')
