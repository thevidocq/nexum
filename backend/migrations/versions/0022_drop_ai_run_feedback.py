"""One AI engine (0.7): the assistant's feedback on replies goes, and the settings drop the AI mode and the kind
and iterations of automatic runs.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-12 16:45:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.helpers import enable_tenant_rls, grant_app_role

revision: str = '0022'
down_revision: str | None = '0021'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_table('ai_run_feedback')
    op.execute("UPDATE ai_settings SET data = data - 'mode' WHERE data ? 'mode'")
    op.execute("UPDATE ai_settings SET data = jsonb_set(data, '{automatic}', "
               "(data->'automatic') - 'kind' - 'max_iterations') WHERE jsonb_typeof(data->'automatic') = 'object'")


def downgrade() -> None:
    op.create_table('ai_run_feedback',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('run_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('value', sa.SmallInteger(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('value IN (-1, 1)', name=op.f('ck_ai_run_feedback_value')),
    sa.ForeignKeyConstraint(['run_id'], ['ai_runs.id'], name=op.f('fk_ai_run_feedback_run_id_ai_runs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_ai_run_feedback_tenant_id_tenants'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_ai_run_feedback_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_run_feedback')),
    sa.UniqueConstraint('run_id', 'user_id', name=op.f('uq_ai_run_feedback_run_id_user_id'))
    )
    op.create_index(op.f('ix_ai_run_feedback_tenant_id'), 'ai_run_feedback', ['tenant_id'], unique=False)
    grant_app_role(["ai_run_feedback"])
    enable_tenant_rls("ai_run_feedback")
