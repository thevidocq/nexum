"""Feedback on AI replies: an analyst marks a reply helpful or not helpful.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-08 20:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.helpers import enable_tenant_rls, grant_app_role

revision: str = '0009'
down_revision: str | None = '0008'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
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


def downgrade() -> None:
    op.drop_index(op.f('ix_ai_run_feedback_tenant_id'), table_name='ai_run_feedback')
    op.drop_table('ai_run_feedback')
