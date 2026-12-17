"""At most one queued or running AI run per alarm, enforced by the database: two writers (the grouping's case
investigation, an analyst's request, the automatic investigations) never start two runs on one alarm.

Older duplicates (none expected) are ended as interrupted, keeping the newest active run of each alarm.

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-17 16:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0029'
down_revision: str | None = '0028'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        UPDATE ai_runs r SET status = 'failed', error_code = 'interrupted', finished_at = now()
        WHERE r.status IN ('queued', 'running') AND EXISTS (
            SELECT 1 FROM ai_runs n WHERE n.alarm_id = r.alarm_id AND n.status IN ('queued', 'running')
              AND (n.created_at, n.id) > (r.created_at, r.id))
    """)
    op.create_index('uq_ai_runs_one_active', 'ai_runs', ['alarm_id'], unique=True,
                    postgresql_where=sa.text("status IN ('queued', 'running')"))


def downgrade() -> None:
    op.drop_index('uq_ai_runs_one_active', table_name='ai_runs')
