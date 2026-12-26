"""A case has at least two alarms (docs/DESIGN.md, *Cases: grouped at arrival*): an alarm that would continue a closed, old
or full case, and is alone, stays an alarm and remembers that case (`alarms.follows_case_id`). The open cases of one
alarm made until now are dissolved the same way; closed ones stay as they are.

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-26 16:30:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0047'
down_revision: str | None = '0046'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALONE = """
    CREATE TEMPORARY TABLE lone_cases ON COMMIT DROP AS
    SELECT c.id, c.continues_case_id AS follows FROM cases c
    WHERE c.continues_case_id IS NOT NULL
      AND (SELECT count(*) FROM alarms a WHERE a.case_id = c.id AND a.duplicate_of IS NULL) = 1
      AND EXISTS (SELECT 1 FROM alarms a WHERE a.case_id = c.id AND a.duplicate_of IS NULL AND a.state <> 'closed')
"""


def upgrade() -> None:
    op.add_column("alarms", sa.Column("follows_case_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(op.f("fk_alarms_follows_case_id_cases"), "alarms", "cases", ["follows_case_id"], ["id"],
                          ondelete="SET NULL")
    op.create_index("ix_alarms_follows_case", "alarms", ["follows_case_id"],
                    postgresql_where=sa.text("follows_case_id IS NOT NULL"))
    op.execute(ALONE)
    # One that continued a case dissolved here continues the one before it, however many there are in a row.
    op.execute("""
        WITH RECURSIVE last(id, follows) AS (
          SELECT id, follows FROM lone_cases
          UNION ALL
          SELECT last.id, x.follows FROM last JOIN lone_cases x ON x.id = last.follows
        )
        UPDATE lone_cases d SET follows = last.follows FROM last
        WHERE last.id = d.id AND last.follows NOT IN (SELECT id FROM lone_cases)
    """)
    op.execute("UPDATE cases c SET continues_case_id = d.follows FROM lone_cases d WHERE c.continues_case_id = d.id")
    op.execute("""
        UPDATE ai_runs r SET review_state = CASE WHEN coalesce((r.result->'verdict'->>'needs_analyst')::boolean, true)
                                                 THEN 'needs_analyst' ELSE 'awaiting' END
        FROM alarms a JOIN lone_cases d ON d.id = a.case_id WHERE r.alarm_id = a.id AND r.review_state = 'in_case'
    """)
    op.execute("""
        UPDATE alarms a SET case_id = NULL, case_role = NULL, case_status = NULL, version = a.version + 1,
                            follows_case_id = CASE WHEN a.duplicate_of IS NULL THEN d.follows END
        FROM lone_cases d WHERE a.case_id = d.id
    """)
    op.execute("DELETE FROM cases WHERE id IN (SELECT id FROM lone_cases)")


def downgrade() -> None:
    op.drop_index("ix_alarms_follows_case", table_name="alarms")
    op.drop_constraint(op.f("fk_alarms_follows_case_id_cases"), "alarms", type_="foreignkey")
    op.drop_column("alarms", "follows_case_id")
