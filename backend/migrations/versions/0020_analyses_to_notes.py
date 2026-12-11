"""Analyses become notes: each analyst's analysis is written to the alarm's timeline as a note (same author and
time) and the `analyses` table is dropped. The verdict of the investigation, the closing outcome and its note and
the timeline's notes carry the analyst's assessment.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-11 22:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.helpers import enable_tenant_rls, grant_app_role

revision: str = '0020'
down_revision: str | None = '0019'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _part(label: str, column: str) -> str:
    return f"CASE WHEN nullif(btrim({column}), '') IS NOT NULL THEN '{label}: ' || btrim({column}) END"


def upgrade() -> None:
    body = ", ".join([
        "'Analysis'",
        _part("Proposed outcome", "proposed_outcome"),
        _part("Hypothesis", "hypothesis"),
        _part("Evidence", "evidence"),
        _part("Impact", "impact"),
        _part("Recommendations", "recommendations"),
        _part("Note", "note"),
    ])
    op.execute(f"""
        INSERT INTO journal_entries (id, tenant_id, alarm_id, author_id, author_label, type, body,
                                     organization_visible, sync_to_source, details, created_at)
        SELECT gen_random_uuid(), tenant_id, alarm_id, author_id, author_label, 'note',
               concat_ws(E'\\n', {body}), false, false,
               jsonb_build_object('migrated_from', 'analysis', 'analysis_id', id::text), created_at
        FROM analyses
    """)
    op.drop_table('analyses')


def downgrade() -> None:
    # The table comes back empty: the notes written from the analyses stay in the timeline.
    op.create_table('analyses',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('alarm_id', sa.UUID(), nullable=False),
    sa.Column('hypothesis', sa.Text(), nullable=True),
    sa.Column('evidence', sa.Text(), nullable=True),
    sa.Column('impact', sa.Text(), nullable=True),
    sa.Column('recommendations', sa.Text(), nullable=True),
    sa.Column('proposed_outcome', sa.String(length=32), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('author_id', sa.UUID(), nullable=True),
    sa.Column('author_label', sa.String(length=254), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("proposed_outcome IS NULL OR proposed_outcome IN ('true_positive_malicious', 'true_positive_authorized', 'benign', 'false_positive', 'duplicate')", name=op.f('ck_analyses_proposed_outcome')),
    sa.ForeignKeyConstraint(['alarm_id'], ['alarms.id'], name=op.f('fk_analyses_alarm_id_alarms'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_analyses_author_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_analyses_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analyses')),
    )
    op.create_index(op.f('ix_analyses_alarm_id'), 'analyses', ['alarm_id'], unique=False)
    op.create_index('ix_analyses_alarm_id_created_at', 'analyses', ['alarm_id', 'created_at'], unique=False)
    grant_app_role(["analyses"], privileges="SELECT, INSERT")
    enable_tenant_rls("analyses")
