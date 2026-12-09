"""Investigation agent: runs of kind 'investigation' and their steps.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-09 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers import enable_tenant_rls, grant_app_role

revision: str = '0010'
down_revision: str | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f('ck_ai_runs_kind'), 'ai_runs', type_='check')
    op.create_check_constraint(op.f('ck_ai_runs_kind'), 'ai_runs', "kind IN ('analysis', 'question', 'investigation')")
    op.create_table('investigation_steps',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('run_id', sa.UUID(), nullable=False),
    sa.Column('alarm_id', sa.UUID(), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('plan', 'query', 'context', 'related', 'verdict')", name=op.f('ck_investigation_steps_kind')),
    sa.CheckConstraint("status IN ('ok', 'held', 'refused', 'failed')", name=op.f('ck_investigation_steps_status')),
    sa.ForeignKeyConstraint(['alarm_id'], ['alarms.id'], name=op.f('fk_investigation_steps_alarm_id_alarms'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_id'], ['ai_runs.id'], name=op.f('fk_investigation_steps_run_id_ai_runs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_investigation_steps_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_investigation_steps')),
    sa.UniqueConstraint('run_id', 'seq', name=op.f('uq_investigation_steps_run_id_seq'))
    )
    op.create_index('ix_investigation_steps_alarm', 'investigation_steps', ['alarm_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_investigation_steps_tenant_id'), 'investigation_steps', ['tenant_id'], unique=False)
    grant_app_role(["investigation_steps"])
    enable_tenant_rls("investigation_steps")


def downgrade() -> None:
    op.drop_index(op.f('ix_investigation_steps_tenant_id'), table_name='investigation_steps')
    op.drop_index('ix_investigation_steps_alarm', table_name='investigation_steps')
    op.drop_table('investigation_steps')
    op.execute("DELETE FROM ai_runs WHERE kind = 'investigation'")
    op.drop_constraint(op.f('ck_ai_runs_kind'), 'ai_runs', type_='check')
    op.create_check_constraint(op.f('ck_ai_runs_kind'), 'ai_runs', "kind IN ('analysis', 'question')")
