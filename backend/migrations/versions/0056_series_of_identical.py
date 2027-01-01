"""Only identical alarms are duplicates (docs/DESIGN.md, *Duplicates*): the open occurrences with an entity that the first
of their series does not have become alarms of their own, or series of their own when they are identical to one another.
They are looked at again by the grouping, as new alarms are.

Revision ID: 0056
Revises: 0055
Create Date: 2027-01-01 18:40:00
"""
import ipaddress
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0056'
down_revision: str | None = '0055'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KIND = {"account": "identity", "user": "identity", "mailbox": "identity", "host": "machine", "device": "machine", "ip": "ip"}


def _same(one: tuple[str, str], other: tuple[str, str]) -> bool:
    """As app.cases.keys on the day of this migration: an account or a host with or without its domain."""
    kind = KIND.get(one[0], "other")
    if kind != KIND.get(other[0], "other"):
        return False
    a, b = _full(*one), _full(*other)
    if a == b:
        return True
    if kind == "ip":
        try:
            x, y = ipaddress.ip_address(a), ipaddress.ip_address(b)
        except ValueError:
            return False
        return x.version == y.version == 6 and ipaddress.ip_network((x, 64), strict=False) == ipaddress.ip_network((y, 64), strict=False)
    short, short2 = _short(one[0], a), _short(other[0], b)
    return short is not None and short == short2 and (a == short or b == short2)


def _full(type_: str, value: str) -> str:
    v = (value or "").strip().lower()
    return v.rsplit("\\", 1)[-1] if type_ in ("account", "user") else v


def _short(type_: str, full: str) -> str | None:
    if type_ in ("account", "user"):
        return full.split("@", 1)[0]
    if type_ in ("host", "device") and ":" not in full and not full.replace(".", "").isdigit():
        return full.split(".", 1)[0]
    return None


def _within(one: list[tuple[str, str]], other: list[tuple[str, str]]) -> bool:
    return all(any(_same(x, y) for y in other) for x in one)


def upgrade() -> None:
    db = op.get_bind()
    rows = db.execute(sa.text("""
        SELECT id, duplicate_of FROM alarms WHERE duplicate_of IS NOT NULL AND state = 'in_series'
        ORDER BY coalesce(first_event_at, created_at), id
    """)).all()
    entities: dict = {}
    for alarm_id, type_, value in db.execute(sa.text("""
        SELECT e.alarm_id, e.type, e.value FROM alarm_entities e WHERE e.alarm_id IN (
            SELECT id FROM alarms WHERE duplicate_of IS NOT NULL AND state = 'in_series'
            UNION SELECT duplicate_of FROM alarms WHERE duplicate_of IS NOT NULL AND state = 'in_series')
    """)).all():
        entities.setdefault(alarm_id, []).append((type_, value))
    series: dict = {}  # of each first alarm: the first of each new series that comes out of it
    for alarm_id, first in rows:
        own = entities.get(alarm_id, [])
        if _within(own, entities.get(first, [])):
            continue
        apart = series.setdefault(first, [])
        head = next((h for h in apart if _within(own, entities[h]) and _within(entities[h], own)), None)
        if head is not None:
            db.execute(sa.text("UPDATE alarms SET duplicate_of = :head, case_id = NULL, case_status = NULL, "
                               "version = version + 1 WHERE id = :id"), {"head": head, "id": alarm_id})
            continue
        apart.append(alarm_id)
        db.execute(sa.text("""
            UPDATE alarms SET duplicate_of = NULL, state = CASE WHEN owner_id IS NULL THEN 'new' ELSE 'acknowledged' END,
                              case_id = NULL, case_role = NULL, case_status = NULL, grouping_checked_at = NULL,
                              version = version + 1
            WHERE id = :id
        """), {"id": alarm_id})
        db.execute(sa.text("""
            INSERT INTO journal_entries (id, tenant_id, alarm_id, author_label, type, body, organization_visible,
                                         sync_to_source, details)
            SELECT gen_random_uuid(), tenant_id, id, 'Nexum', 'state_change',
                   'Separated from its series: it has entities that its first alarm does not have.', false, false,
                   jsonb_build_object('event', 'separated', 'user', 'Nexum', 'original', cast(:first AS text))
            FROM alarms WHERE id = :id
        """), {"id": alarm_id, "first": str(first)})


def downgrade() -> None:
    """The alarms separated stay so."""
