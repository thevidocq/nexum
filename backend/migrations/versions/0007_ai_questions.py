"""AI assistant on the alarm: a run is an analysis or an analyst's question.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-07 09:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0007'
down_revision: str | None = '0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('ai_runs', sa.Column('kind', sa.String(length=16), server_default='analysis', nullable=False))
    op.add_column('ai_runs', sa.Column('question', sa.Text(), nullable=True))
    op.create_check_constraint('kind', 'ai_runs', "kind IN ('analysis', 'question')")
    op.create_check_constraint('question', 'ai_runs', "(kind = 'question') = (question IS NOT NULL)")


def downgrade() -> None:
    op.drop_constraint('ck_ai_runs_question', 'ai_runs', type_='check')
    op.drop_constraint('ck_ai_runs_kind', 'ai_runs', type_='check')
    op.drop_column('ai_runs', 'question')
    op.drop_column('ai_runs', 'kind')
