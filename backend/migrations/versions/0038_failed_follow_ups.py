"""A failed follow-up no longer stands for the verdict it was to continue: those already stored stop waiting for an
analyst (app/ai/standing.py, state_when_failed).

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-22 18:30:00
"""
from collections.abc import Sequence

from alembic import op

revision: str = '0038'
down_revision: str | None = '0037'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        UPDATE ai_runs r SET review_state = NULL
        WHERE r.question IS NOT NULL AND r.status = 'failed' AND r.trigger = 'manual'
          AND r.review_state = 'needs_analyst'
          AND (SELECT coalesce(p.review_state, '') FROM ai_runs p
               WHERE p.investigation_id = r.investigation_id AND p.id <> r.id AND p.created_at <= r.created_at
                 AND NOT (p.question IS NOT NULL AND p.status = 'failed')
               ORDER BY p.created_at DESC LIMIT 1) <> 'rejected'
    """)


def downgrade() -> None:
    op.execute("UPDATE ai_runs SET review_state = 'needs_analyst' "
               "WHERE question IS NOT NULL AND status = 'failed' AND review_state IS NULL "
               "AND error_code NOT IN ('stopped', 'interrupted')")
