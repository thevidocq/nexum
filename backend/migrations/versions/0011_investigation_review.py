"""Investigation review: the analyst's decision on a proposed verdict, follow-up requests, dismissed queries.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-09 11:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0011'
down_revision: str | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('ai_runs', sa.Column('review_state', sa.String(length=16), nullable=True))
    op.add_column('ai_runs', sa.Column('reviewed_by', sa.UUID(), nullable=True))
    op.add_column('ai_runs', sa.Column('reviewed_label', sa.String(length=254), nullable=True))
    op.add_column('ai_runs', sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('ai_runs', sa.Column('review_reason', sa.Text(), nullable=True))
    op.add_column('ai_runs', sa.Column('approved_update', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('ai_runs', sa.Column('version', sa.Integer(), server_default='1', nullable=False))
    op.create_foreign_key(op.f('fk_ai_runs_reviewed_by_users'), 'ai_runs', 'users', ['reviewed_by'], ['id'],
                          ondelete='SET NULL')
    op.create_check_constraint('review_state', 'ai_runs',
                               "review_state IN ('awaiting', 'needs_analyst', 'approved', 'rejected')")
    op.create_index('ix_ai_runs_review', 'ai_runs', ['tenant_id', 'kind', 'review_state', 'created_at'])
    # An investigation may carry the analyst's follow-up request in `question`.
    op.drop_constraint(op.f('ck_ai_runs_question'), 'ai_runs', type_='check')
    op.create_check_constraint('question', 'ai_runs',
                               "(kind <> 'question' OR question IS NOT NULL) AND (kind <> 'analysis' OR question IS NULL)")
    op.drop_constraint(op.f('ck_investigation_steps_kind'), 'investigation_steps', type_='check')
    op.create_check_constraint('kind', 'investigation_steps',
                               "kind IN ('request', 'plan', 'query', 'context', 'related', 'verdict')")
    op.drop_constraint(op.f('ck_investigation_steps_status'), 'investigation_steps', type_='check')
    op.create_check_constraint('status', 'investigation_steps', "status IN ('ok', 'held', 'dismissed', 'refused', 'failed')")


def downgrade() -> None:
    op.execute("DELETE FROM investigation_steps WHERE kind = 'request' OR status = 'dismissed'")
    op.drop_constraint(op.f('ck_investigation_steps_status'), 'investigation_steps', type_='check')
    op.create_check_constraint('status', 'investigation_steps', "status IN ('ok', 'held', 'refused', 'failed')")
    op.drop_constraint(op.f('ck_investigation_steps_kind'), 'investigation_steps', type_='check')
    op.create_check_constraint('kind', 'investigation_steps', "kind IN ('plan', 'query', 'context', 'related', 'verdict')")
    op.execute("UPDATE ai_runs SET question = NULL WHERE kind = 'investigation'")
    op.drop_constraint(op.f('ck_ai_runs_question'), 'ai_runs', type_='check')
    op.create_check_constraint('question', 'ai_runs', "(kind = 'question') = (question IS NOT NULL)")
    op.drop_index('ix_ai_runs_review', table_name='ai_runs')
    op.drop_constraint(op.f('ck_ai_runs_review_state'), 'ai_runs', type_='check')
    op.drop_constraint(op.f('fk_ai_runs_reviewed_by_users'), 'ai_runs', type_='foreignkey')
    for col in ('version', 'approved_update', 'review_reason', 'reviewed_at', 'reviewed_label', 'reviewed_by',
                'review_state'):
        op.drop_column('ai_runs', col)
