"""Deleting all the alarms or cases of organizations (docs/DESIGN.md, *Purge*): the application role cannot delete journal
entries, so the deletion is a function of the owner that works only on the tenant of the transaction. With the indexes
that the references to a deleted row need: without them each one reads a whole table.

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-25 22:10:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = '0045'
down_revision: str | None = '0044'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES = (("ix_journal_refers_to", "journal_entries", "refers_to"), ("ix_cases_lead_alarm", "cases", "lead_alarm_id"),
           ("ix_cases_continues", "cases", "continues_case_id"), ("ix_outbox_run", "outbox", "run_id"),
           ("ix_case_merge_case", "case_merge_proposals", "case_id"), ("ix_case_merge_alarm", "case_merge_proposals", "alarm_id"))
SIGNATURE = "purge_organizations(uuid[], boolean)"


def upgrade() -> None:
    for name, table, column in INDEXES:
        op.create_index(name, table, [column], postgresql_where=sa.text(f"{column} IS NOT NULL"))
    op.execute("""
        CREATE FUNCTION purge_organizations(p_organizations uuid[], p_alarms boolean)
        RETURNS TABLE (alarms bigint, cases bigint)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
        DECLARE
          t uuid := nullif(current_setting('app.tenant_id', true), '')::uuid;
        BEGIN
          IF t IS NULL OR current_setting('app.scope', true) IS DISTINCT FROM 'tenant' THEN
            RAISE EXCEPTION 'purge_organizations needs the scope of a tenant';
          END IF;
          alarms := 0;
          IF p_alarms THEN
            DELETE FROM public.alarms a WHERE a.tenant_id = t AND a.organization_id = ANY (p_organizations);
            GET DIAGNOSTICS alarms = ROW_COUNT;
          ELSE
            UPDATE public.alarms a SET case_id = NULL, case_role = NULL, case_status = NULL, version = a.version + 1
            WHERE a.tenant_id = t AND a.organization_id = ANY (p_organizations) AND a.case_id IS NOT NULL;
          END IF;
          DELETE FROM public.cases c WHERE c.tenant_id = t AND c.organization_id = ANY (p_organizations);
          GET DIAGNOSTICS cases = ROW_COUNT;
          RETURN NEXT;
        END $$
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {SIGNATURE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {SIGNATURE} TO {get_settings().app_db_role}")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION {SIGNATURE}")
    for name, table, _ in INDEXES:
        op.drop_index(name, table_name=table)
