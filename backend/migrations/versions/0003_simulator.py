"""Source simulator: simulated tenants and connectors.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('tenants', sa.Column('simulated', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('connectors', sa.Column('simulated', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    op.drop_column('connectors', 'simulated')
    op.drop_column('tenants', 'simulated')
