"""A bad source record is kept once per connector: read again, it counts an occurrence instead of a new row (a
record the source returns on every poll filled the table and kept the connector partial).

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-17 23:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0032'
down_revision: str | None = '0031'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('ingest_quarantine', sa.Column('record_key', sa.String(220), nullable=True))
    op.add_column('ingest_quarantine', sa.Column('occurrences', sa.Integer(), nullable=False, server_default='1'))
    op.add_column('ingest_quarantine', sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False,
                                                 server_default=sa.func.now()))
    op.execute("UPDATE ingest_quarantine SET last_seen_at = ts, record_key = CASE WHEN external_id IS NOT NULL "
               "THEN 'id:' || left(external_id, 200) ELSE 'md5:' || md5(coalesce(payload::text, '')) END")
    # Rows kept more than once: the latest stays, with the count of the others.
    op.execute("""
        WITH ranked AS (
            SELECT id, count(*) OVER w AS n, max(ts) OVER w AS last, row_number() OVER (w ORDER BY id DESC) AS rn
            FROM ingest_quarantine WINDOW w AS (PARTITION BY connector_id, record_key))
        UPDATE ingest_quarantine q SET occurrences = r.n, last_seen_at = r.last FROM ranked r
        WHERE q.id = r.id AND r.rn = 1 AND r.n > 1
    """)
    op.execute("""
        DELETE FROM ingest_quarantine q USING ingest_quarantine k
        WHERE q.connector_id = k.connector_id AND q.record_key = k.record_key AND q.id < k.id
    """)
    op.alter_column('ingest_quarantine', 'record_key', nullable=False)
    op.create_unique_constraint('uq_quarantine_record', 'ingest_quarantine', ['connector_id', 'record_key'])


def downgrade() -> None:
    op.drop_constraint('uq_quarantine_record', 'ingest_quarantine', type_='unique')
    op.drop_column('ingest_quarantine', 'last_seen_at')
    op.drop_column('ingest_quarantine', 'occurrences')
    op.drop_column('ingest_quarantine', 'record_key')
