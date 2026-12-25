"""A name given by the analyst to a case (docs/DESIGN.md, *Cases*); without one it is named after its subjects.

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-25 10:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0044'
down_revision: str | None = '0043'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('cases', sa.Column('name', sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column('cases', 'name')
