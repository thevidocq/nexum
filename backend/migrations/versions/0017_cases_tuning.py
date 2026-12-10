"""Cases (correlated alarms) and detection tuning proposals.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-10 19:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers import enable_tenant_rls, grant_app_role

revision: str = '0017'
down_revision: str | None = '0016'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('cases',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('number', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('title', sa.String(length=500), nullable=False),
    sa.Column('reason', sa.String(length=16), nullable=False),
    sa.Column('shared', sa.String(length=300), nullable=True),
    sa.Column('severity', sa.String(length=16), nullable=False),
    sa.Column('alarm_count', sa.Integer(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("reason IN ('duplicate', 'chain', 'manual')", name=op.f('ck_cases_reason')),
    sa.CheckConstraint("severity IN ('critical', 'high', 'medium', 'low')", name=op.f('ck_cases_severity')),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_cases_organization_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_cases_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cases')),
    sa.UniqueConstraint('number', name=op.f('uq_cases_number')),
    )
    op.create_index(op.f('ix_cases_tenant_id'), 'cases', ['tenant_id'], unique=False)
    op.create_index('ix_cases_tenant_updated', 'cases', ['tenant_id', 'updated_at'], unique=False)
    op.add_column('alarms', sa.Column('case_id', sa.UUID(), nullable=True))
    op.create_foreign_key(op.f('fk_alarms_case_id_cases'), 'alarms', 'cases', ['case_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_alarms_case_id'), 'alarms', ['case_id'], unique=False)

    op.create_table('tuning_proposals',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('connector_id', sa.UUID(), nullable=False),
    sa.Column('rule_name', sa.String(length=300), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('false_positives', sa.Integer(), nullable=False),
    sa.Column('window_days', sa.Integer(), nullable=False),
    sa.Column('alarm_ids', postgresql.ARRAY(sa.UUID()), nullable=False),
    sa.Column('common', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('query_language', sa.String(length=16), nullable=True),
    sa.Column('exclusion', sa.Text(), nullable=False),
    sa.Column('rationale', sa.Text(), nullable=False),
    sa.Column('drafted_by', sa.String(length=16), nullable=False),
    sa.Column('decided_label', sa.String(length=254), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('open', 'accepted', 'dismissed')", name=op.f('ck_tuning_proposals_status')),
    sa.ForeignKeyConstraint(['connector_id'], ['connectors.id'], name=op.f('fk_tuning_proposals_connector_id_connectors'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_tuning_proposals_organization_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_tuning_proposals_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tuning_proposals')),
    )
    op.create_index('uq_tuning_open', 'tuning_proposals', ['organization_id', 'connector_id', 'rule_name'], unique=True,
                    postgresql_where=sa.text("status = 'open'"))
    op.create_index('ix_tuning_tenant', 'tuning_proposals', ['tenant_id', 'status', 'created_at'], unique=False)
    grant_app_role(['cases', 'tuning_proposals'])
    enable_tenant_rls('cases')
    enable_tenant_rls('tuning_proposals')


def downgrade() -> None:
    op.drop_table('tuning_proposals')
    op.drop_index(op.f('ix_alarms_case_id'), table_name='alarms')
    op.drop_constraint(op.f('fk_alarms_case_id_cases'), 'alarms', type_='foreignkey')
    op.drop_column('alarms', 'case_id')
    op.drop_table('cases')
