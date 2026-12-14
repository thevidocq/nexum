"""An occurrence of a series has a state of its own: `in_series` (open, handled with the series' first alarm).

Also repairs series detected before 0.8 among alarms imported together: an alarm marked as repeating itself (it was
the series' first: hidden from the queue) and an occurrence of an occurrence (now of the series' first).

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-14 21:30:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = '0026'
down_revision: str | None = '0025'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "state IN ('new', 'acknowledged', 'waiting_organization', 'escalated', 'closed')"
NEW = "state IN ('new', 'in_series', 'acknowledged', 'waiting_organization', 'escalated', 'closed')"


def upgrade() -> None:
    op.drop_constraint(op.f('ck_alarms_state'), 'alarms', type_='check')
    op.create_check_constraint(op.f('ck_alarms_state'), 'alarms', NEW)
    op.execute("UPDATE alarms SET duplicate_of = NULL WHERE duplicate_of = id")
    op.execute("UPDATE alarms a SET duplicate_of = b.duplicate_of FROM alarms b "
               "WHERE a.duplicate_of = b.id AND b.duplicate_of IS NOT NULL AND b.duplicate_of <> a.id")
    # The open occurrences already in a series.
    op.execute("UPDATE alarms SET state = 'in_series', version = version + 1 "
               "WHERE duplicate_of IS NOT NULL AND state <> 'closed'")


def downgrade() -> None:
    op.execute("UPDATE alarms SET state = CASE WHEN owner_id IS NULL THEN 'new' ELSE 'acknowledged' END "
               "WHERE state = 'in_series'")
    op.drop_constraint(op.f('ck_alarms_state'), 'alarms', type_='check')
    op.create_check_constraint(op.f('ck_alarms_state'), 'alarms', OLD)
