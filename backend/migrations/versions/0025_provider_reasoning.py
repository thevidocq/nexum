"""A provider's reasoning setting: how much the model reasons before it answers (default | off | low | medium | high).

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-13 17:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0025'
down_revision: str | None = '0024'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('llm_providers', sa.Column('reasoning', sa.String(10), nullable=False, server_default='default'))
    op.create_check_constraint('reasoning', 'llm_providers', "reasoning IN ('default', 'off', 'low', 'medium', 'high')")


def downgrade() -> None:
    op.drop_constraint(op.f('ck_llm_providers_reasoning'), 'llm_providers', type_='check')
    op.drop_column('llm_providers', 'reasoning')
