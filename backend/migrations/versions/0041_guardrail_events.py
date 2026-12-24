"""Guardrails: when each one intervened.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-24 16:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.helpers import enable_tenant_rls, grant_app_role

revision: str = '0041'
down_revision: str | None = '0040'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('guardrail_events',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('tenant_id', sa.UUID(), nullable=False),
        sa.Column('organization_id', sa.UUID(), nullable=False),
        sa.Column('alarm_id', sa.UUID(), nullable=False),
        sa.Column('guardrail', sa.String(length=40), nullable=False),
        sa.Column('detail', sa.String(length=200), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_guardrail_events_tenant_id_tenants'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_guardrail_events_organization_id_organizations'),
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['alarm_id'], ['alarms.id'], name=op.f('fk_guardrail_events_alarm_id_alarms'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_guardrail_events')),
    )
    op.create_index(op.f('ix_guardrail_events_tenant_id'), 'guardrail_events', ['tenant_id'])
    op.create_index(op.f('ix_guardrail_events_alarm_id'), 'guardrail_events', ['alarm_id'])
    op.create_index('ix_guardrail_events_organization', 'guardrail_events', ['organization_id', 'created_at'])
    op.create_index('ix_guardrail_events_created_at', 'guardrail_events', ['created_at'])
    grant_app_role(['guardrail_events'], 'SELECT, INSERT, DELETE')
    enable_tenant_rls('guardrail_events')


def downgrade() -> None:
    op.drop_table('guardrail_events')
