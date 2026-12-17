"""Each user's alarm queue as they last left it (view, sort, filters): sign-in takes them back there.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-17 09:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = '0027'
down_revision: str | None = '0026'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('users', sa.Column('alarm_queue_state', JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'alarm_queue_state')
