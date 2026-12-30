"""The longest reply of a model is a setting of the model (`llm_providers.max_reply_tokens`, NULL: automatic, worked out
from its context window), instead of numbers fixed in the code (docs/DESIGN.md, *Any model*).

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-30 11:30:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0052'
down_revision: str | None = '0051'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('llm_providers', sa.Column('max_reply_tokens', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('llm_providers', 'max_reply_tokens')
