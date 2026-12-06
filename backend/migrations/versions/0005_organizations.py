"""A tenant's clients are organizations: rename customer to organization in tables, columns, keys and values.

Constraint and index names follow the naming convention of the models, so they are renamed with the tables.
The audit log keeps its history unchanged (hash chain): earlier records still read `customer.*`.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-06 17:30:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = '0005'
down_revision: str | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALARM_STATES = "'new', 'acknowledged', 'in_progress', '{waiting}', 'escalated', 'closed'"
ENTRY_TYPES = ("'note', 'action', '{communication}', 'state_change', 'assignment', 'enrichment', 'mentis', "
               "'ingestion', 'sync'")


def _rename(old: str, new: str) -> None:
    """Rename tables, columns, constraints and indexes whose names contain `old`."""
    op.execute(f"""
    DO $$
    DECLARE r record;
    BEGIN
      FOR r IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
               WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p') AND c.relname LIKE '%{old}%' LOOP
        EXECUTE format('ALTER TABLE %I RENAME TO %I', r.relname, replace(r.relname, '{old}', '{new}'));
      END LOOP;
      FOR r IN SELECT table_name, column_name FROM information_schema.columns
               WHERE table_schema = current_schema() AND column_name LIKE '%{old}%' LOOP
        EXECUTE format('ALTER TABLE %I RENAME COLUMN %I TO %I', r.table_name, r.column_name,
                       replace(r.column_name, '{old}', '{new}'));
      END LOOP;
      FOR r IN SELECT con.conname, rel.relname FROM pg_constraint con
               JOIN pg_class rel ON rel.oid = con.conrelid JOIN pg_namespace n ON n.oid = rel.relnamespace
               WHERE n.nspname = current_schema() AND con.conname LIKE '%{old}%' LOOP
        EXECUTE format('ALTER TABLE %I RENAME CONSTRAINT %I TO %I', r.relname, r.conname,
                       replace(r.conname, '{old}', '{new}'));
      END LOOP;
      FOR r IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
               WHERE n.nspname = current_schema() AND c.relkind = 'i' AND c.relname LIKE '%{old}%' LOOP
        EXECUTE format('ALTER INDEX %I RENAME TO %I', r.relname, replace(r.relname, '{old}', '{new}'));
      END LOOP;
    END $$;
    """)


def _values(old: str, new: str) -> None:
    op.drop_constraint(op.f('ck_alarms_state'), 'alarms', type_='check')
    op.drop_constraint(op.f('ck_journal_entries_type'), 'journal_entries', type_='check')
    op.execute(f"UPDATE alarms SET state = 'waiting_{new}' WHERE state = 'waiting_{old}'")
    op.execute(f"UPDATE journal_entries SET type = '{new}_communication' WHERE type = '{old}_communication'")
    op.create_check_constraint(op.f('ck_alarms_state'), 'alarms', f"state IN ({ALARM_STATES.format(waiting=f'waiting_{new}')})")
    op.create_check_constraint(op.f('ck_journal_entries_type'), 'journal_entries',
                               f"type IN ({ENTRY_TYPES.format(communication=f'{new}_communication')})")


def upgrade() -> None:
    _rename('customer', 'organization')
    _values('customer', 'organization')


def downgrade() -> None:
    _values('organization', 'customer')
    _rename('organization', 'customer')
