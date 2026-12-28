"""The verdict of a case is the case's (docs/DESIGN.md, *A case of its own*): its runs say which case they decide
(`ai_runs.case_id`), instead of being those of the alarm that leads it. The lead becomes the alarm the verdict is about
(`cases.main_alarm_id`), and nothing else hangs on it.

The investigations of the lead become the case's, those made for its analyses aside. A verdict that another alarm of an
open case still had to be decided on its own is decided with the case.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-28 11:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0051'
down_revision: str | None = '0050'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = "status IN ('queued', 'running')"


def _indexes(own: str, case: str, column: str) -> None:
    op.drop_index("uq_ai_runs_one_active_case", table_name="ai_runs")
    op.drop_index("uq_ai_runs_one_active", table_name="ai_runs")
    op.create_index("uq_ai_runs_one_active", "ai_runs", ["alarm_id"], unique=True, postgresql_where=sa.text(f"{ACTIVE} AND {own}"))
    op.create_index("uq_ai_runs_one_active_case", "ai_runs", [column], unique=True,
                    postgresql_where=sa.text(f"{ACTIVE} AND {case}"))


def _states(*values: str) -> None:
    op.drop_constraint(op.f("ck_ai_runs_review_state"), "ai_runs", type_="check")
    op.create_check_constraint(op.f("ck_ai_runs_review_state"), "ai_runs",
                               f"review_state IN ({', '.join(repr(v) for v in values)})")


def upgrade() -> None:
    _states("awaiting", "needs_analyst", "approved", "rejected", "in_case", "superseded")
    op.alter_column("cases", "lead_alarm_id", new_column_name="main_alarm_id")
    op.execute("ALTER INDEX ix_cases_lead_alarm RENAME TO ix_cases_main_alarm")
    op.execute("ALTER TABLE cases RENAME CONSTRAINT fk_cases_lead_alarm_id_alarms TO fk_cases_main_alarm_id_alarms")
    op.add_column("ai_runs", sa.Column("case_id", postgresql.UUID(as_uuid=True),
                                       sa.ForeignKey("cases.id", ondelete="SET NULL"), nullable=True))
    op.execute("""
        UPDATE ai_runs r SET case_id = c.id FROM cases c
        WHERE r.alarm_id = c.main_alarm_id AND r.kind = 'investigation' AND r.trigger <> 'case'
    """)
    op.execute("""
        UPDATE ai_runs r SET review_state = 'in_case', version = r.version + 1 FROM alarms a
        WHERE a.id = r.alarm_id AND a.case_id IS NOT NULL AND r.case_id IS NULL
          AND r.review_state IN ('awaiting', 'needs_analyst')
    """)
    # An alarm with its own investigation and the one made for its case both going on: that of the case stays.
    op.execute(f"""
        UPDATE ai_runs r SET status = 'failed', error_code = 'stopped', finished_at = now()
        WHERE {ACTIVE} AND case_id IS NULL AND trigger <> 'case' AND EXISTS (
          SELECT 1 FROM ai_runs o WHERE o.alarm_id = r.alarm_id AND o.trigger = 'case' AND o.status IN ('queued', 'running'))
    """)  # noqa: S608 - constant
    _indexes("case_id IS NULL", "case_id IS NOT NULL", "case_id")
    op.create_index("ix_ai_runs_case", "ai_runs", ["case_id", "created_at"], postgresql_where=sa.text("case_id IS NOT NULL"))


def downgrade() -> None:
    op.execute("UPDATE ai_runs SET review_state = NULL WHERE review_state = 'superseded'")
    _states("awaiting", "needs_analyst", "approved", "rejected", "in_case")
    # One active run of each trigger for an alarm: an own investigation beside the case's ends.
    op.execute(f"""
        UPDATE ai_runs r SET status = 'failed', error_code = 'stopped', finished_at = now()
        WHERE {ACTIVE} AND case_id IS NULL AND trigger <> 'case' AND EXISTS (
          SELECT 1 FROM ai_runs o WHERE o.alarm_id = r.alarm_id AND o.case_id IS NOT NULL AND o.status IN ('queued', 'running'))
    """)  # noqa: S608 - constant
    op.drop_index("ix_ai_runs_case", table_name="ai_runs")
    _indexes("trigger <> 'case'", "trigger = 'case'", "alarm_id")
    op.drop_column("ai_runs", "case_id")
    op.execute("ALTER TABLE cases RENAME CONSTRAINT fk_cases_main_alarm_id_alarms TO fk_cases_lead_alarm_id_alarms")
    op.execute("ALTER INDEX ix_cases_main_alarm RENAME TO ix_cases_lead_alarm")
    op.alter_column("cases", "main_alarm_id", new_column_name="lead_alarm_id")
