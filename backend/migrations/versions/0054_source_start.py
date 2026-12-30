"""Where the reading of a source starts, and the alarms purged that its next readings would bring back.

- `connector_state.read_from`: the moment the first run reads from, kept: with no record at the first run, each run
  computed it again, and a source set to start from now never imported anything.
- `connector_state.purged`: the records deleted by a purge that are within the minutes read again at each run, with the
  change they had: they come back only when they change in the source.
- indexes for the retention of the runs.
- `integrations.last_ok_at`, `last_error_at`, `last_error_code`: whether an integration answers.
- `ai_runs.not_before`: an automatic investigation over a usage limit waits in the queue until then.

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-30 16:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0054'
down_revision: str | None = '0053'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("connector_state", sa.Column("read_from", sa.DateTime(timezone=True)))
    op.add_column("connector_state", sa.Column("purged", postgresql.JSONB()))
    op.create_index("ix_connector_runs_started", "connector_runs", ["started_at"])
    op.create_index("ix_quarantine_run", "ingest_quarantine", ["run_id"])
    op.add_column("integrations", sa.Column("last_ok_at", sa.DateTime(timezone=True)))
    op.add_column("integrations", sa.Column("last_error_at", sa.DateTime(timezone=True)))
    op.add_column("integrations", sa.Column("last_error_code", sa.String(40)))
    op.add_column("ai_runs", sa.Column("not_before", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("ai_runs", "not_before")
    op.drop_column("integrations", "last_error_code")
    op.drop_column("integrations", "last_error_at")
    op.drop_column("integrations", "last_ok_at")
    op.drop_index("ix_quarantine_run", "ingest_quarantine")
    op.drop_index("ix_connector_runs_started", "connector_runs")
    op.drop_column("connector_state", "purged")
    op.drop_column("connector_state", "read_from")
