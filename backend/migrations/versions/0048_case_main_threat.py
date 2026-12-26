"""The verdict of a case is about its most serious threat (docs/DESIGN.md, *A case: every alarm investigated*): the first
alarm is investigated on its own too, beside the case's run, so an alarm may have one of each at once; and the runs that
give a case's verdict are marked (`ai_runs.of_case`), never taken for what one alarm was found to be.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-26 19:40:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0048'
down_revision: str | None = '0047'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "status IN ('queued', 'running')"


def upgrade() -> None:
    op.add_column("ai_runs", sa.Column("of_case", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.execute("""
        UPDATE ai_runs SET of_case = true WHERE investigation_id IN (
          SELECT r.investigation_id FROM ai_runs r JOIN investigation_steps s ON s.run_id = r.id WHERE s.kind = 'analysis')
    """)
    op.drop_index("uq_ai_runs_one_active", table_name="ai_runs")
    op.create_index("uq_ai_runs_one_active", "ai_runs", ["alarm_id"], unique=True,
                    postgresql_where=sa.text(f"{ACTIVE} AND trigger <> 'case'"))
    op.create_index("uq_ai_runs_one_active_case", "ai_runs", ["alarm_id"], unique=True,
                    postgresql_where=sa.text(f"{ACTIVE} AND trigger = 'case'"))


def downgrade() -> None:
    op.execute(f"UPDATE ai_runs SET status = 'failed', error_code = 'stopped', finished_at = now() "  # noqa: S608 - constant
               f"WHERE {ACTIVE} AND trigger = 'case'")
    op.drop_index("uq_ai_runs_one_active_case", table_name="ai_runs")
    op.drop_index("uq_ai_runs_one_active", table_name="ai_runs")
    op.create_index("uq_ai_runs_one_active", "ai_runs", ["alarm_id"], unique=True, postgresql_where=sa.text(ACTIVE))
    op.drop_column("ai_runs", "of_case")
