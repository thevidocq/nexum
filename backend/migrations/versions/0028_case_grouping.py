"""Cases grouped at arrival and confirmed by the analyst (docs/DESIGN.md, *Cases: grouped at arrival*).

- cases: `status` (to_verify, confirmed), the event window of its alarms (`first_event_at`, `last_event_at`),
  `continues_case_id` (a case that continues a closed or full one), reason `grouping`;
- alarms: `case_status` (to_verify, confirmed) and `grouping_checked_at` (when the grouping looked at it);
- case_exclusions: an alarm taken out of a case never rejoins it automatically;
- case_merge_proposals: an alarm that matched two cases: merging them is proposed, never done automatically.

Existing cases and their alarms are confirmed; existing alarms are marked as already looked at by the grouping.

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-17 11:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.helpers import enable_tenant_rls, grant_app_role

revision: str = '0028'
down_revision: str | None = '0027'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_REASON = "reason IN ('duplicate', 'chain', 'manual')"
NEW_REASON = "reason IN ('duplicate', 'chain', 'manual', 'grouping')"


def upgrade() -> None:
    op.add_column('cases', sa.Column('status', sa.String(length=16), nullable=False, server_default='confirmed'))
    op.create_check_constraint(op.f('ck_cases_status'), 'cases', "status IN ('to_verify', 'confirmed')")
    op.add_column('cases', sa.Column('first_event_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('cases', sa.Column('last_event_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('cases', sa.Column('continues_case_id', sa.UUID(), nullable=True))
    op.create_foreign_key(op.f('fk_cases_continues_case_id_cases'), 'cases', 'cases', ['continues_case_id'], ['id'],
                          ondelete='SET NULL')
    op.drop_constraint(op.f('ck_cases_reason'), 'cases', type_='check')
    op.create_check_constraint(op.f('ck_cases_reason'), 'cases', NEW_REASON)
    op.execute("""
        UPDATE cases c SET first_event_at = w.first_at, last_event_at = w.last_at
        FROM (SELECT case_id, min(coalesce(first_event_at, created_at)) AS first_at,
                     max(coalesce(last_event_at, first_event_at, created_at)) AS last_at
              FROM alarms WHERE case_id IS NOT NULL AND duplicate_of IS NULL GROUP BY case_id) w
        WHERE w.case_id = c.id
    """)

    op.add_column('alarms', sa.Column('case_status', sa.String(length=16), nullable=True))
    op.create_check_constraint(op.f('ck_alarms_case_status'), 'alarms',
                               "case_status IS NULL OR case_status IN ('to_verify', 'confirmed')")
    op.execute("UPDATE alarms SET case_status = 'confirmed' WHERE case_id IS NOT NULL")
    op.add_column('alarms', sa.Column('grouping_checked_at', sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE alarms SET grouping_checked_at = now()")
    op.create_index('ix_alarms_grouping_pending', 'alarms', ['created_at'],
                    postgresql_where=sa.text('grouping_checked_at IS NULL'))

    op.create_table('case_exclusions',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('alarm_id', sa.UUID(), nullable=False),
    sa.Column('by_label', sa.String(length=254), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_case_exclusions_tenant_id_tenants'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['case_id'], ['cases.id'], name=op.f('fk_case_exclusions_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['alarm_id'], ['alarms.id'], name=op.f('fk_case_exclusions_alarm_id_alarms'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_exclusions')),
    sa.UniqueConstraint('case_id', 'alarm_id', name=op.f('uq_case_exclusions_case_id')),
    )
    op.create_index(op.f('ix_case_exclusions_alarm_id'), 'case_exclusions', ['alarm_id'], unique=False)

    op.create_table('case_merge_proposals',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('case_id', sa.UUID(), nullable=False),
    sa.Column('other_case_id', sa.UUID(), nullable=False),
    sa.Column('alarm_id', sa.UUID(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('decided_label', sa.String(length=254), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('open', 'merged', 'dismissed')", name=op.f('ck_case_merge_proposals_status')),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_case_merge_proposals_tenant_id_tenants'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['case_id'], ['cases.id'], name=op.f('fk_case_merge_proposals_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['other_case_id'], ['cases.id'], name=op.f('fk_case_merge_proposals_other_case_id_cases'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['alarm_id'], ['alarms.id'], name=op.f('fk_case_merge_proposals_alarm_id_alarms'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_case_merge_proposals')),
    )
    op.create_index('uq_case_merge_open', 'case_merge_proposals', ['case_id', 'other_case_id'], unique=True,
                    postgresql_where=sa.text("status = 'open'"))
    op.create_index(op.f('ix_case_merge_proposals_other_case_id'), 'case_merge_proposals', ['other_case_id'])
    grant_app_role(['case_exclusions', 'case_merge_proposals'])
    enable_tenant_rls('case_exclusions')
    enable_tenant_rls('case_merge_proposals')


def downgrade() -> None:
    op.drop_table('case_merge_proposals')
    op.drop_table('case_exclusions')
    op.drop_index('ix_alarms_grouping_pending', table_name='alarms')
    op.drop_column('alarms', 'grouping_checked_at')
    op.drop_constraint(op.f('ck_alarms_case_status'), 'alarms', type_='check')
    op.drop_column('alarms', 'case_status')
    op.execute("UPDATE cases SET reason = 'chain' WHERE reason = 'grouping'")
    op.drop_constraint(op.f('ck_cases_reason'), 'cases', type_='check')
    op.create_check_constraint(op.f('ck_cases_reason'), 'cases', OLD_REASON)
    op.drop_constraint(op.f('fk_cases_continues_case_id_cases'), 'cases', type_='foreignkey')
    op.drop_column('cases', 'continues_case_id')
    op.drop_column('cases', 'last_event_at')
    op.drop_column('cases', 'first_event_at')
    op.drop_constraint(op.f('ck_cases_status'), 'cases', type_='check')
    op.drop_column('cases', 'status')
