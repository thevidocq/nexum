"""Mentis is each tenant's own connection: the platform's Mentis address and key (no longer inherited by tenants)
are removed, so no unused key stays stored.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-17 23:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = '0031'
down_revision: str | None = '0030'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE ai_settings SET data = data - 'mentis', mentis_key_enc = NULL, version = version + 1 "
               "WHERE level = 'platform' AND (data ? 'mentis' OR mentis_key_enc IS NOT NULL)")


def downgrade() -> None:
    pass  # the removed key is not restored: enter it again
