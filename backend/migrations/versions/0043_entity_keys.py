"""The matching keys of an entity (app/cases/keys.py) stored and indexed: duplicates and grouping computed them for every
entity of the period, for each new alarm, which took minutes with thousands of alarms. Columns and not an index on the
expression: under row-level security PostgreSQL uses an index only with functions it knows to be leakproof.

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-24 20:00:00
"""
from collections.abc import Sequence

from alembic import op

revision: str = '0043'
down_revision: str | None = '0042'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LOWERED = "lower(trim(both from value))"
FULL = rf"CASE WHEN type IN ('account', 'user') THEN regexp_replace({LOWERED}, '^.*\\', '') ELSE {LOWERED} END"
SHORT = (f"CASE WHEN type IN ('account', 'user') THEN split_part({FULL}, '@', 1) "
         f"WHEN type IN ('host', 'device') AND {LOWERED} !~ '^([0-9.]+|.*:.*)$' THEN split_part({LOWERED}, '.', 1) END")


def upgrade() -> None:
    # One statement: the table is written again once.
    op.get_bind().exec_driver_sql(f"ALTER TABLE alarm_entities ADD COLUMN key_full text GENERATED ALWAYS AS ({FULL}) STORED, "
                                  f"ADD COLUMN key_short text GENERATED ALWAYS AS ({SHORT}) STORED")
    op.create_index('ix_alarm_entities_key_full', 'alarm_entities', ['key_full'])
    op.create_index('ix_alarm_entities_key_short', 'alarm_entities', ['key_short'])


def downgrade() -> None:
    op.drop_index('ix_alarm_entities_key_short', table_name='alarm_entities')
    op.drop_index('ix_alarm_entities_key_full', table_name='alarm_entities')
    op.drop_column('alarm_entities', 'key_short')
    op.drop_column('alarm_entities', 'key_full')
