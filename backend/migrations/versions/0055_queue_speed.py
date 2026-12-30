"""Indexes for a large installation: the whole queue in its usual order, the alarms of the last hours, and the search.

The search looks for a part of a title or of an entity value: trigram indexes (`pg_trgm`, part of PostgreSQL). Under
row-level security PostgreSQL does not use them, because ILIKE is not marked leakproof: `search_alarms` reads as the owner,
limited to the tenant of the transaction as the policies are, and returns ids only.

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-30 22:30:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = '0055'
down_revision: str | None = '0054'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SIGNATURE = "search_alarms(uuid, text, text, boolean)"


def upgrade() -> None:
    op.create_index("ix_alarms_severity", "alarms", ["tenant_id", sa.text("severity_rank DESC"), sa.text("created_at DESC"),
                                                     sa.text("id DESC")], postgresql_where=sa.text("duplicate_of IS NULL"))
    op.create_index("ix_alarms_created", "alarms", ["tenant_id", "created_at"])
    op.create_index("ix_alarms_reference", "alarms", ["tenant_id", "external_ref"])
    op.create_index("ix_alarms_external_id", "alarms", ["tenant_id", "external_id"])
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_index("ix_alarms_title_search", "alarms", ["title"], postgresql_using="gin",
                    postgresql_ops={"title": "gin_trgm_ops"})
    op.create_index("ix_alarm_entities_search", "alarm_entities", ["value"], postgresql_using="gin",
                    postgresql_ops={"value": "gin_trgm_ops"})
    # Alarms with this reference or identifier of the source, or a part of an entity value or (`p_titles`) of the title. An
    # occurrence found by its reference gives the alarm it repeats too.
    op.execute("""
        CREATE FUNCTION search_alarms(p_tenant uuid, p_term text, p_pattern text, p_titles boolean)
        RETURNS SETOF uuid
        LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
        BEGIN
          IF current_setting('app.scope', true) IS DISTINCT FROM 'platform'
             AND nullif(current_setting('app.tenant_id', true), '')::uuid IS DISTINCT FROM p_tenant THEN
            RETURN;
          END IF;
          RETURN QUERY
            WITH named AS (SELECT a.id, a.duplicate_of FROM public.alarms a WHERE a.tenant_id = p_tenant
                           AND (a.external_ref IN (p_term, '#' || ltrim(p_term, '#')) OR a.external_id = p_term))
            SELECT n.id FROM named n
            UNION SELECT n.duplicate_of FROM named n WHERE n.duplicate_of IS NOT NULL
            UNION SELECT e.alarm_id FROM public.alarm_entities e WHERE e.tenant_id = p_tenant AND e.value ILIKE p_pattern
            UNION SELECT a.id FROM public.alarms a WHERE p_titles AND a.tenant_id = p_tenant AND a.title ILIKE p_pattern;
        END $$
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {SIGNATURE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {SIGNATURE} TO {get_settings().app_db_role}")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION {SIGNATURE}")
    op.drop_index("ix_alarm_entities_search", "alarm_entities")
    op.drop_index("ix_alarms_title_search", "alarms")
    op.drop_index("ix_alarms_external_id", "alarms")
    op.drop_index("ix_alarms_reference", "alarms")
    op.drop_index("ix_alarms_created", "alarms")
    op.drop_index("ix_alarms_severity", "alarms")
