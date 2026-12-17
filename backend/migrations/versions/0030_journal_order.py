"""Journal entries keep the order they were written in: entries of one transaction share its start time, so a
sequence number orders them (an import's "Imported from" before its "Duplicate of").

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-17 19:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.helpers import grant_app_role

revision: str = '0030'
down_revision: str | None = '0029'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('journal_entries', sa.Column('seq', sa.BigInteger(), sa.Identity(always=False), nullable=False))
    grant_app_role([])  # the application role inserts through the new sequence


def downgrade() -> None:
    op.drop_column('journal_entries', 'seq')
