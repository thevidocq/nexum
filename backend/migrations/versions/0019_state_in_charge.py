"""One working state: `in_progress` merged into `acknowledged` (in charge).

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-11 21:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = '0019'
down_revision: str | None = '0018'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "state IN ('new', 'acknowledged', 'in_progress', 'waiting_organization', 'escalated', 'closed')"
NEW = "state IN ('new', 'acknowledged', 'waiting_organization', 'escalated', 'closed')"


def upgrade() -> None:
    # An alarm in progress without an owner (released after it was worked on) goes back to new.
    op.execute("UPDATE alarms SET state = CASE WHEN owner_id IS NULL THEN 'new' ELSE 'acknowledged' END "
               "WHERE state = 'in_progress'")
    op.drop_constraint(op.f('ck_alarms_state'), 'alarms', type_='check')
    op.create_check_constraint(op.f('ck_alarms_state'), 'alarms', NEW)


def downgrade() -> None:
    op.drop_constraint(op.f('ck_alarms_state'), 'alarms', type_='check')
    op.create_check_constraint(op.f('ck_alarms_state'), 'alarms', OLD)
