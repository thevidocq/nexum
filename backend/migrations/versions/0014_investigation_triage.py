"""Investigation: the first-stage classification of the alarm (step kind 'triage').

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-09 17:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = '0014'
down_revision: str | None = '0013'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f('ck_investigation_steps_kind'), 'investigation_steps', type_='check')
    op.create_check_constraint('kind', 'investigation_steps',
                               "kind IN ('request', 'triage', 'plan', 'query', 'context', 'related', 'verdict')")


def downgrade() -> None:
    op.execute("DELETE FROM investigation_steps WHERE kind = 'triage'")
    op.drop_constraint(op.f('ck_investigation_steps_kind'), 'investigation_steps', type_='check')
    op.create_check_constraint('kind', 'investigation_steps',
                               "kind IN ('request', 'plan', 'query', 'context', 'related', 'verdict')")
