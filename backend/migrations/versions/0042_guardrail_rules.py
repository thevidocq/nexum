"""Guardrails: the rules an organization adds.

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-24 17:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers import enable_tenant_rls, grant_app_role

revision: str = '0042'
down_revision: str | None = '0041'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # First: it reads the audit log, and what follows locks the alarms until the end.
    op.create_index('ix_audit_log_guardrails', 'audit_log', ['tenant_id', sa.text('id DESC')],
                    postgresql_where=sa.text("action LIKE 'guardrail.%'"))
    op.create_table('guardrail_rules',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('tenant_id', sa.UUID(), nullable=False),
        sa.Column('organization_id', sa.UUID(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('conditions', postgresql.JSONB(), nullable=False),
        sa.Column('actions', postgresql.JSONB(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_guardrail_rules_tenant_id_tenants'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_guardrail_rules_organization_id_organizations'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_guardrail_rules')),
    )
    op.create_index(op.f('ix_guardrail_rules_tenant_id'), 'guardrail_rules', ['tenant_id'])
    op.create_index('uq_guardrail_rules_name', 'guardrail_rules', ['organization_id', sa.text('lower(name)')], unique=True)
    grant_app_role(['guardrail_rules'])
    enable_tenant_rls('guardrail_rules')
    op.add_column('guardrail_events', sa.Column('rule_id', sa.UUID(), nullable=True))
    op.create_foreign_key(op.f('fk_guardrail_events_rule_id_guardrail_rules'), 'guardrail_events', 'guardrail_rules',
                          ['rule_id'], ['id'], ondelete='CASCADE')
    op.add_column('alarms', sa.Column('base_severity', sa.String(length=16), nullable=True))
    op.create_index(op.f('ix_guardrail_events_rule_id'), 'guardrail_events', ['rule_id'])


def downgrade() -> None:
    op.drop_index('ix_audit_log_guardrails', 'audit_log')
    # Without the rules, an alarm one of them raised has its source's severity again.
    op.execute("UPDATE alarms SET severity = base_severity WHERE base_severity IS NOT NULL")
    op.drop_column('alarms', 'base_severity')
    op.execute("DELETE FROM guardrail_events WHERE rule_id IS NOT NULL")
    op.drop_column('guardrail_events', 'rule_id')
    op.drop_table('guardrail_rules')
