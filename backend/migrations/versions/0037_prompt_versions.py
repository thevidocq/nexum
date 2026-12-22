"""Prompts as data: versions per platform and tenant, and the versions each AI run used.

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-22 14:30:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings
from migrations.helpers import enable_tenant_rls, grant_app_role

revision: str = '0037'
down_revision: str | None = '0036'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OWNER = sa.text("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)")


def upgrade() -> None:
    op.create_table('prompt_versions',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('tenant_id', sa.UUID(), nullable=True),
        sa.Column('key', sa.String(length=60), nullable=False),
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('base_hash', sa.String(length=64), nullable=False),
        sa.Column('author_id', sa.UUID(), nullable=True),
        sa.Column('author_label', sa.String(length=254), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_prompt_versions_tenant_id_tenants'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_prompt_versions_author_id_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_prompt_versions')),
    )
    op.create_index(op.f('ix_prompt_versions_tenant_id'), 'prompt_versions', ['tenant_id'])
    op.create_index('uq_prompt_versions_number', 'prompt_versions', [OWNER, 'key', 'number'], unique=True)
    op.create_index('uq_prompt_versions_active', 'prompt_versions', [OWNER, 'key'], unique=True,
                    postgresql_where=sa.text('active'))
    # Append-only for the application: a version is never rewritten or deleted, only put in or out of force.
    grant_app_role(['prompt_versions'], 'SELECT, INSERT')
    op.execute(f"GRANT UPDATE (active) ON TABLE prompt_versions TO {get_settings().app_db_role}")
    enable_tenant_rls('prompt_versions')
    op.add_column('ai_runs', sa.Column('prompts', postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column('ai_runs', 'prompts')
    op.drop_table('prompt_versions')
