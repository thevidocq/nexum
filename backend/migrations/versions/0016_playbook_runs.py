"""SOAR playbook runs through the outbox: an item may target an organization's integration instead of the source.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-10 18:40:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0016'
down_revision: str | None = '0015'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('outbox', sa.Column('integration_id', sa.UUID(), nullable=True))
    op.create_foreign_key(op.f('fk_outbox_integration_id_integrations'), 'outbox', 'integrations', ['integration_id'],
                          ['id'], ondelete='CASCADE')
    op.alter_column('outbox', 'connector_id', existing_type=sa.UUID(), nullable=True)
    op.drop_constraint(op.f('ck_outbox_kind'), 'outbox', type_='check')
    op.create_check_constraint(op.f('ck_outbox_kind'), 'outbox', "kind IN ('source_update', 'playbook_run')")
    op.create_check_constraint(op.f('ck_outbox_target'), 'outbox',
                               "(kind = 'source_update' AND connector_id IS NOT NULL) OR "
                               "(kind = 'playbook_run' AND integration_id IS NOT NULL)")


def downgrade() -> None:
    op.execute("DELETE FROM outbox WHERE kind = 'playbook_run'")
    op.drop_constraint(op.f('ck_outbox_target'), 'outbox', type_='check')
    op.drop_constraint(op.f('ck_outbox_kind'), 'outbox', type_='check')
    op.create_check_constraint(op.f('ck_outbox_kind'), 'outbox', "kind IN ('source_update')")
    op.alter_column('outbox', 'connector_id', existing_type=sa.UUID(), nullable=False)
    op.drop_constraint(op.f('fk_outbox_integration_id_integrations'), 'outbox', type_='foreignkey')
    op.drop_column('outbox', 'integration_id')
