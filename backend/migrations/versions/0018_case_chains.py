"""Cases as attack chains: lead alarm, subjects, alarm roles; duplicates as proposals on open alarms.

The cases formed at ingestion by 0.5 (shared entity) are removed: cases are now reconstructed by the investigation.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-10 21:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0018'
down_revision: str | None = '0017'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE alarms SET case_id = NULL WHERE case_id IS NOT NULL")
    op.execute("DELETE FROM cases")
    op.add_column('cases', sa.Column('lead_alarm_id', sa.UUID(), nullable=True))
    op.add_column('cases', sa.Column('subjects', postgresql.JSONB(astext_type=sa.Text()),
                                     server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.create_foreign_key('fk_cases_lead_alarm_id_alarms', 'cases', 'alarms', ['lead_alarm_id'], ['id'],
                          ondelete='SET NULL')
    op.add_column('alarms', sa.Column('case_role', sa.String(length=500), nullable=True))
    op.create_index(op.f('ix_alarms_duplicate_of'), 'alarms', ['duplicate_of'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_alarms_duplicate_of'), table_name='alarms')
    op.drop_column('alarms', 'case_role')
    op.drop_constraint('fk_cases_lead_alarm_id_alarms', 'cases', type_='foreignkey')
    op.drop_column('cases', 'subjects')
    op.drop_column('cases', 'lead_alarm_id')
