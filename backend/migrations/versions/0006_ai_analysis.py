"""AI analysis: settings on three levels, language model providers, analysis runs, request log.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-06 18:15:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers import enable_tenant_rls, grant_app_role

revision: str = '0006'
down_revision: str | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('ai_requests',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=True),
    sa.Column('run_id', sa.UUID(), nullable=True),
    sa.Column('service', sa.String(length=8), nullable=False),
    sa.Column('provider_id', sa.UUID(), nullable=True),
    sa.Column('model', sa.String(length=120), nullable=True),
    sa.Column('purpose', sa.String(length=40), nullable=False),
    sa.Column('input_tokens', sa.Integer(), nullable=False),
    sa.Column('output_tokens', sa.Integer(), nullable=False),
    sa.Column('duration_ms', sa.Integer(), nullable=False),
    sa.Column('outcome', sa.String(length=16), nullable=False),
    sa.Column('error_code', sa.String(length=60), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("service IN ('llm', 'mentis')", name=op.f('ck_ai_requests_service')),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_ai_requests_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_requests'))
    )
    op.create_index('ix_ai_requests_tenant_time', 'ai_requests', ['tenant_id', 'created_at'], unique=False)
    op.create_table('llm_providers',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=True),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('kind', sa.String(length=24), nullable=False),
    sa.Column('model', sa.String(length=120), nullable=False),
    sa.Column('endpoint', sa.String(length=300), nullable=True),
    sa.Column('api_version', sa.String(length=40), nullable=True),
    sa.Column('context_window', sa.Integer(), nullable=False),
    sa.Column('api_key_enc', sa.Text(), nullable=True),
    sa.Column('shared', sa.Boolean(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('anthropic', 'openai', 'azure_openai', 'openai_compatible', 'simulated')", name=op.f('ck_llm_providers_kind')),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_llm_providers_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_llm_providers'))
    )
    op.create_index(op.f('ix_llm_providers_tenant_id'), 'llm_providers', ['tenant_id'], unique=False)
    op.create_index('uq_llm_providers_owner_name', 'llm_providers', [sa.literal_column("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"), sa.literal_column('lower(name)')], unique=True)
    op.create_table('ai_settings',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('level', sa.String(length=16), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=True),
    sa.Column('organization_id', sa.UUID(), nullable=True),
    sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('mentis_key_enc', sa.Text(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(level = 'organization') = (organization_id IS NOT NULL)", name=op.f('ck_ai_settings_organization_owner')),
    sa.CheckConstraint("(level = 'platform') = (tenant_id IS NULL)", name=op.f('ck_ai_settings_platform_owner')),
    sa.CheckConstraint("level IN ('platform', 'tenant', 'organization')", name=op.f('ck_ai_settings_level')),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_ai_settings_organization_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_ai_settings_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_settings'))
    )
    op.create_index(op.f('ix_ai_settings_organization_id'), 'ai_settings', ['organization_id'], unique=False)
    op.create_index(op.f('ix_ai_settings_tenant_id'), 'ai_settings', ['tenant_id'], unique=False)
    op.create_index('uq_ai_settings_owner', 'ai_settings', [sa.literal_column("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"), sa.literal_column("coalesce(organization_id, '00000000-0000-0000-0000-000000000000'::uuid)")], unique=True)
    op.create_table('ai_runs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('alarm_id', sa.UUID(), nullable=False),
    sa.Column('mode', sa.String(length=16), nullable=False),
    sa.Column('trigger', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('provider_id', sa.UUID(), nullable=True),
    sa.Column('model', sa.String(length=120), nullable=True),
    sa.Column('result', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('error_code', sa.String(length=60), nullable=True),
    sa.Column('error_message', sa.String(length=500), nullable=True),
    sa.Column('input_tokens', sa.Integer(), nullable=False),
    sa.Column('output_tokens', sa.Integer(), nullable=False),
    sa.Column('requested_by', sa.UUID(), nullable=True),
    sa.Column('requested_label', sa.String(length=254), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("mode IN ('mentis', 'llm', 'hybrid')", name=op.f('ck_ai_runs_mode')),
    sa.CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name=op.f('ck_ai_runs_status')),
    sa.CheckConstraint("trigger IN ('manual', 'automatic')", name=op.f('ck_ai_runs_trigger')),
    sa.ForeignKeyConstraint(['alarm_id'], ['alarms.id'], name=op.f('fk_ai_runs_alarm_id_alarms'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_ai_runs_organization_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['provider_id'], ['llm_providers.id'], name=op.f('fk_ai_runs_provider_id_llm_providers'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['requested_by'], ['users.id'], name=op.f('fk_ai_runs_requested_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_ai_runs_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_runs'))
    )
    op.create_index('ix_ai_runs_alarm', 'ai_runs', ['alarm_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_ai_runs_tenant_id'), 'ai_runs', ['tenant_id'], unique=False)

    grant_app_role(["ai_settings", "llm_providers", "ai_runs"])
    # The request log is append-only for the application.
    grant_app_role(["ai_requests"], privileges="SELECT, INSERT")
    # Platform rows (tenant_id NULL) are visible in platform scope only.
    for table in ("ai_settings", "llm_providers", "ai_runs", "ai_requests"):
        enable_tenant_rls(table)


def downgrade() -> None:
    op.drop_index(op.f('ix_ai_runs_tenant_id'), table_name='ai_runs')
    op.drop_index('ix_ai_runs_alarm', table_name='ai_runs')
    op.drop_table('ai_runs')
    op.drop_index('uq_ai_settings_owner', table_name='ai_settings')
    op.drop_index(op.f('ix_ai_settings_tenant_id'), table_name='ai_settings')
    op.drop_index(op.f('ix_ai_settings_organization_id'), table_name='ai_settings')
    op.drop_table('ai_settings')
    op.drop_index('uq_llm_providers_owner_name', table_name='llm_providers')
    op.drop_index(op.f('ix_llm_providers_tenant_id'), table_name='llm_providers')
    op.drop_table('llm_providers')
    op.drop_index('ix_ai_requests_tenant_time', table_name='ai_requests')
    op.drop_table('ai_requests')
