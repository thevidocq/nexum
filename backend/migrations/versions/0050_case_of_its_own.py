"""A case has its own owner, state and outcome (docs/DESIGN.md, *A case of its own*): until now they were those of its lead
alarm, and moved with it. Each case takes them from its lead; when nobody has the lead, from the alarm of it that somebody
has. Its open alarms then get the same owner and state: a case is worked on as one.

The downgrade drops them: the lead has them already.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-28 10:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0050'
down_revision: str | None = '0049'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

WORKED = "a.duplicate_of IS NULL AND a.state NOT IN ('closed', 'in_series')"


def upgrade() -> None:
    op.add_column("cases", sa.Column("owner_id", postgresql.UUID(as_uuid=True),
                                     sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("cases", sa.Column("state", sa.String(24), nullable=False, server_default="new"))
    op.add_column("cases", sa.Column("outcome", sa.String(32), nullable=True))
    op.add_column("cases", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_cases_owner", "cases", ["owner_id"], postgresql_where=sa.text("owner_id IS NOT NULL"))
    # Closed: none of its alarms is open.
    op.execute(f"""
        UPDATE cases c SET state = 'closed', outcome = COALESCE(
            (SELECT a.outcome FROM alarms a WHERE a.case_id = c.id AND a.duplicate_of IS NULL
              AND a.outcome = 'true_positive_malicious' LIMIT 1), l.outcome),
          owner_id = l.owner_id, closed_at = l.closed_at
        FROM alarms l WHERE l.id = c.lead_alarm_id
          AND NOT EXISTS (SELECT 1 FROM alarms a WHERE a.case_id = c.id AND {WORKED})
    """)  # noqa: S608 - constant
    # Open: as its lead; with a lead nobody has, as the alarm of it that somebody took last.
    op.execute(f"""
        UPDATE cases c SET owner_id = s.owner_id,
          state = CASE WHEN s.owner_id IS NOT NULL AND s.state = 'new' THEN 'acknowledged' ELSE s.state END
        FROM (SELECT DISTINCT ON (a.case_id) a.case_id, a.owner_id, a.state FROM alarms a JOIN cases k ON k.id = a.case_id
              WHERE {WORKED} ORDER BY a.case_id, (a.owner_id IS NULL), (a.id IS DISTINCT FROM k.lead_alarm_id),
                a.owner_active_at DESC NULLS LAST, a.id) s
        WHERE s.case_id = c.id
    """)  # noqa: S608 - constant
    op.execute(f"""
        INSERT INTO journal_entries (id, tenant_id, alarm_id, author_label, type, body, details, organization_visible,
          sync_to_source, created_at)
        SELECT gen_random_uuid(), a.tenant_id, a.id, 'Nexum', 'enrichment',
          'Owner and state: those of case CASE-' || c.number || '.',
          jsonb_build_object('event', 'owner_from_case', 'case', 'CASE-' || c.number, 'from', a.owner_id, 'to', c.owner_id),
          false, false, now()
        FROM alarms a JOIN cases c ON c.id = a.case_id
        WHERE {WORKED} AND a.owner_id IS DISTINCT FROM c.owner_id
    """)  # noqa: S608 - constant
    op.execute(f"""
        UPDATE alarms a SET owner_id = c.owner_id, state = c.state, version = a.version + 1,
          acknowledged_at = CASE WHEN c.owner_id IS NULL THEN a.acknowledged_at ELSE COALESCE(a.acknowledged_at, now()) END,
          owner_active_at = CASE WHEN c.owner_id IS NULL THEN NULL
                                 WHEN a.owner_id = c.owner_id THEN a.owner_active_at ELSE now() END
        FROM cases c WHERE c.id = a.case_id AND {WORKED}
          AND (a.owner_id, a.state) IS DISTINCT FROM (c.owner_id, c.state)
    """)  # noqa: S608 - constant


def downgrade() -> None:
    op.drop_index("ix_cases_owner", table_name="cases")
    for column in ("closed_at", "outcome", "state", "owner_id"):
        op.drop_column("cases", column)
