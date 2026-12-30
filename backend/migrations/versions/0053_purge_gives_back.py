"""Purge of the cases alone (docs/DESIGN.md, *Purge*): their alarms have their own verdicts to decide again, as when a case is
dissolved (app.ai.standing, `give_back` and `release`). The function dates from before the verdicts of a case were its own
(0046, 0051): it left alarms with a verdict nobody could decide, and could leave one with two investigations queued.

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-30 11:00:00
"""
from collections.abc import Sequence

from alembic import op

revision: str = '0053'
down_revision: str | None = '0052'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

HEAD = """
    CREATE OR REPLACE FUNCTION purge_organizations(p_organizations uuid[], p_alarms boolean)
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
"""
GIVE_BACK = """
        -- A verdict about several alarms is of none of them.
        UPDATE public.ai_runs r SET review_state = 'superseded', version = r.version + 1
        WHERE r.tenant_id = t AND r.organization_id = ANY (p_organizations) AND r.case_id IS NOT NULL AND r.of_case
          AND r.review_state IN ('awaiting', 'needs_analyst');
        -- Never two investigations of one alarm: the case's gives way to its own.
        UPDATE public.ai_runs r SET status = 'failed', error_code = 'stopped', error_message = 'The case was deleted.',
          finished_at = now(), review_state = NULL
        WHERE r.tenant_id = t AND r.organization_id = ANY (p_organizations) AND r.case_id IS NOT NULL
          AND r.status IN ('queued', 'running')
          AND (EXISTS (SELECT 1 FROM public.ai_runs o WHERE o.alarm_id = r.alarm_id AND o.id <> r.id
                       AND o.status IN ('queued', 'running') AND (o.case_id IS NULL OR o.id < r.id)));
        UPDATE public.ai_runs r SET case_id = NULL
        WHERE r.tenant_id = t AND r.organization_id = ANY (p_organizations) AND r.case_id IS NOT NULL;
        -- The last verdict of each alarm alone, held for the case's, is its own to decide.
        UPDATE public.ai_runs r SET version = r.version + 1, review_state =
          CASE WHEN coalesce((r.result #>> '{verdict,needs_analyst}')::boolean, true) THEN 'needs_analyst' ELSE 'awaiting' END
        WHERE r.tenant_id = t AND r.organization_id = ANY (p_organizations) AND r.review_state = 'in_case'
          AND r.id = (SELECT o.id FROM public.ai_runs o WHERE o.alarm_id = r.alarm_id AND o.kind = 'investigation'
                      AND o.case_id IS NULL AND o.review_state IS DISTINCT FROM 'superseded'
                      AND NOT (o.question IS NOT NULL AND o.status = 'failed' AND o.review_state IS NULL)
                      ORDER BY o.created_at DESC LIMIT 1);
"""
TAIL = """
      END IF;
      DELETE FROM public.cases c WHERE c.tenant_id = t AND c.organization_id = ANY (p_organizations);
      GET DIAGNOSTICS cases = ROW_COUNT;
      RETURN NEXT;
    END $$
"""


def upgrade() -> None:
    op.execute(HEAD + GIVE_BACK + TAIL)


def downgrade() -> None:
    op.execute(HEAD + TAIL)
