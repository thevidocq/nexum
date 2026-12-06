"""Interface themes: user choice and tenant default.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-06 14:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('tenants', sa.Column('default_theme', sa.String(length=8), server_default='dark', nullable=False))
    op.create_check_constraint('ck_tenants_default_theme', 'tenants', "default_theme IN ('dark', 'grey', 'light')")
    op.add_column('users', sa.Column('theme', sa.String(length=8), nullable=True))
    op.create_check_constraint('ck_users_theme', 'users', "theme IS NULL OR theme IN ('dark', 'grey', 'light')")


def downgrade() -> None:
    op.drop_constraint('ck_users_theme', 'users', type_='check')
    op.drop_column('users', 'theme')
    op.drop_constraint('ck_tenants_default_theme', 'tenants', type_='check')
    op.drop_column('tenants', 'default_theme')
