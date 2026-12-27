"""An alarm from another public IP address is no duplicate (docs/DESIGN.md, *Duplicates*): the open occurrences that came
from other addresses than the first of their series become alarms of their own, or series of their own when they share
one. They are looked at again by the grouping, as new alarms are.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-27 22:20:00
"""
import ipaddress
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0049'
down_revision: str | None = '0048'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _public(values: list[str]) -> set[str]:
    out = set()
    for value in values:
        try:
            address = ipaddress.ip_address(value.strip())
        except ValueError:
            continue
        if address.is_global:
            out.add(str(address if address.version == 4 else ipaddress.ip_network((address, 64), strict=False)))
    return out


def upgrade() -> None:
    db = op.get_bind()
    rows = db.execute(sa.text("""
        SELECT a.id, a.duplicate_of, a.owner_id,
               array_agg(e.value) AS own,
               (SELECT array_agg(f.value) FROM alarm_entities f WHERE f.alarm_id = a.duplicate_of AND f.type = 'ip') AS first
        FROM alarms a JOIN alarm_entities e ON e.alarm_id = a.id AND e.type = 'ip'
        WHERE a.duplicate_of IS NOT NULL AND a.state = 'in_series'
        GROUP BY a.id ORDER BY coalesce(a.first_event_at, a.created_at), a.id
    """)).all()
    series: dict = {}  # of each first alarm: the new series that come out of it, the first of each with its addresses
    for r in rows:
        own, first = _public(r.own), _public(r.first or [])
        if not own or not first or own & first:
            continue
        apart = series.setdefault(r.duplicate_of, [])
        head = next((k for k, addresses in apart if addresses & own), None)
        if head is not None:
            db.execute(sa.text("UPDATE alarms SET duplicate_of = :head, case_id = NULL, case_status = NULL, "
                               "version = version + 1 WHERE id = :id"), {"head": head, "id": r.id})
            continue
        apart.append((r.id, own))
        db.execute(sa.text("""
            UPDATE alarms SET duplicate_of = NULL, state = CASE WHEN owner_id IS NULL THEN 'new' ELSE 'acknowledged' END,
                              case_id = NULL, case_role = NULL, case_status = NULL, grouping_checked_at = NULL,
                              version = version + 1
            WHERE id = :id
        """), {"id": r.id})
        db.execute(sa.text("""
            INSERT INTO journal_entries (id, tenant_id, alarm_id, author_label, type, body, organization_visible,
                                         sync_to_source, details)
            SELECT gen_random_uuid(), tenant_id, id, 'Nexum', 'state_change',
                   'Separated from its series: it came from another public IP address.', false, false,
                   jsonb_build_object('event', 'separated', 'user', 'Nexum', 'original', cast(:first AS text))
            FROM alarms WHERE id = :id
        """), {"id": r.id, "first": str(r.duplicate_of)})


def downgrade() -> None:
    """The alarms separated stay so."""
