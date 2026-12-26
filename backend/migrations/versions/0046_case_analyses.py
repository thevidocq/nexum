"""The analyses of a case (docs/DESIGN.md, *A case: every alarm investigated*): before the investigation of a case, its
other alarms are investigated too, each in a run of its own (`trigger` "case") that belongs to it (`case_run_id`); their
verdicts are decided in the case (`review_state` "in_case") and given to it as steps (`kind` "analysis").

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-26 10:20:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0046'
down_revision: str | None = '0045'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STEPS = ("request", "triage", "plan", "query", "context", "lookup", "related", "verdict")


def _check(table: str, name: str, column: str, values: tuple[str, ...]) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, f"{column} IN ({', '.join(repr(v) for v in values)})")


def upgrade() -> None:
    op.add_column("ai_runs", sa.Column("case_run_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(op.f("fk_ai_runs_case_run_id_ai_runs"), "ai_runs", "ai_runs", ["case_run_id"], ["id"],
                          ondelete="SET NULL")
    op.create_index("ix_ai_runs_case_run", "ai_runs", ["case_run_id"], postgresql_where=sa.text("case_run_id IS NOT NULL"))
    op.add_column("ai_runs", sa.Column("case_analyses", sa.Integer(), nullable=True))
    _check("ai_runs", "trigger", "trigger", ("manual", "automatic", "case"))
    _check("ai_runs", "review_state", "review_state", ("awaiting", "needs_analyst", "approved", "rejected", "in_case"))
    _check("investigation_steps", "kind", "kind", (*STEPS, "analysis"))


def downgrade() -> None:
    op.execute("DELETE FROM investigation_steps WHERE kind = 'analysis'")
    op.execute("UPDATE ai_runs SET review_state = 'needs_analyst' WHERE review_state = 'in_case'")
    op.execute("UPDATE ai_runs SET trigger = 'automatic' WHERE trigger = 'case'")
    _check("investigation_steps", "kind", "kind", STEPS)
    _check("ai_runs", "review_state", "review_state", ("awaiting", "needs_analyst", "approved", "rejected"))
    _check("ai_runs", "trigger", "trigger", ("manual", "automatic"))
    op.drop_column("ai_runs", "case_analyses")
    op.drop_index("ix_ai_runs_case_run", table_name="ai_runs")
    op.drop_constraint(op.f("fk_ai_runs_case_run_id_ai_runs"), "ai_runs", type_="foreignkey")
    op.drop_column("ai_runs", "case_run_id")
