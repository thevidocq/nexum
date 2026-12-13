"""The language model that answered a run: the provider's name as it was then (provider_id and model already exist
but were never filled). Existing runs: from their latest language model request.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-13 10:40:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0024'
down_revision: str | None = '0023'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('ai_runs', sa.Column('provider_name', sa.String(80), nullable=True))
    op.execute("""
        UPDATE ai_runs r SET provider_id = q.provider_id, model = q.model, provider_name = p.name
        FROM (SELECT DISTINCT ON (run_id) run_id, provider_id, model FROM ai_requests
              WHERE service = 'llm' AND run_id IS NOT NULL AND model IS NOT NULL
              ORDER BY run_id, created_at DESC) q
        LEFT JOIN llm_providers p ON p.id = q.provider_id
        WHERE r.id = q.run_id AND r.model IS NULL""")


def downgrade() -> None:
    op.drop_column('ai_runs', 'provider_name')
