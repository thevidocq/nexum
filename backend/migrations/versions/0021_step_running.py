"""A step can be 'running': a consultation of Mentis is shown in the trace as soon as it is asked, completed when
the answer comes ('ok' or 'failed'); a run that ends meanwhile closes it as 'failed'.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-12 07:30:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = '0021'
down_revision: str | None = '0020'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f('ck_investigation_steps_status'), 'investigation_steps', type_='check')
    op.create_check_constraint('status', 'investigation_steps',
                               "status IN ('ok', 'running', 'held', 'dismissed', 'refused', 'failed')")


def downgrade() -> None:
    op.execute("UPDATE investigation_steps SET status = 'failed' WHERE status = 'running'")
    op.drop_constraint(op.f('ck_investigation_steps_status'), 'investigation_steps', type_='check')
    op.create_check_constraint('status', 'investigation_steps',
                               "status IN ('ok', 'held', 'dismissed', 'refused', 'failed')")
