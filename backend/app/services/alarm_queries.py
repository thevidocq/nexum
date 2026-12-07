"""Reading alarms: the queue (views, filters, keyset pagination) and single alarms, always within the actor's scope."""

import base64
import json
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import Select, and_, exists, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Invalid, NotFound
from app.domain.alarm_states import OPEN_STATES
from app.models import Alarm, AlarmEntity, Connector, Organization, User
from app.services.context import Actor

View = Literal["open", "unassigned", "mine", "waiting_organization", "escalated", "closed_recent", "all"]
VIEWS: tuple[str, ...] = ("open", "unassigned", "mine", "waiting_organization", "escalated", "closed_recent")
Sort = Literal["priority", "newest"]
CLOSED_RECENT = timedelta(hours=24)


@dataclass
class Filters:
    view: View = "open"
    severity: list[str] | None = None
    state: list[str] | None = None
    organization_id: list[uuid.UUID] | None = None
    connector_id: list[uuid.UUID] | None = None
    owner_id: uuid.UUID | None = None
    q: str | None = None


def scoped(actor: Actor, q: Select) -> Select:
    """Tenant (row-level security does it too) and organization scope."""
    q = q.where(Alarm.tenant_id == actor.tenant_id)
    scope = actor.organization_scope()
    if scope is not None:
        q = q.where(Alarm.organization_id.in_(scope))
    return q


def _like(value: str) -> str:
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def apply_view(q: Select, view: View, actor: Actor) -> Select:
    if view == "open":
        return q.where(Alarm.state.in_(OPEN_STATES))
    if view == "unassigned":
        return q.where(Alarm.state.in_(OPEN_STATES), Alarm.owner_id.is_(None))
    if view == "mine":
        return q.where(Alarm.state.in_(OPEN_STATES), Alarm.owner_id == actor.user_id)
    if view == "waiting_organization":
        return q.where(Alarm.state == "waiting_organization")
    if view == "escalated":
        return q.where(Alarm.state == "escalated")
    if view == "closed_recent":
        return q.where(Alarm.state == "closed", Alarm.closed_at >= datetime.now(UTC) - CLOSED_RECENT)
    return q


def apply_filters(q: Select, f: Filters, actor: Actor) -> Select:
    q = apply_view(q, f.view, actor)
    if f.severity:
        q = q.where(Alarm.severity.in_(f.severity))
    if f.state:
        q = q.where(Alarm.state.in_(f.state))
    if f.organization_id:
        q = q.where(Alarm.organization_id.in_(f.organization_id))
    if f.connector_id:
        q = q.where(Alarm.connector_id.in_(f.connector_id))
    if f.owner_id:
        q = q.where(Alarm.owner_id == f.owner_id)
    if f.q:
        term = f.q.strip()
        q = q.where(or_(
            Alarm.title.ilike(_like(term), escape="\\"),
            Alarm.external_ref == term,
            Alarm.external_id == term,
            exists().where(and_(AlarmEntity.alarm_id == Alarm.id, AlarmEntity.value.ilike(_like(term), escape="\\"))),
        ))
    return q


def encode_cursor(values: list) -> str:
    return base64.urlsafe_b64encode(json.dumps(values, default=str).encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> list:
    try:
        return json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
    except (ValueError, json.JSONDecodeError) as exc:
        raise Invalid("invalid_cursor", "The page cursor is not valid.") from exc


@dataclass
class QueueRow:
    alarm: Alarm
    organization_name: str
    organization_code: str
    connector_name: str
    owner_name: str | None


async def list_alarms(db: AsyncSession, actor: Actor, f: Filters, sort: Sort, cursor: str | None,
                      limit: int) -> tuple[list[QueueRow], str | None, int]:
    base = apply_filters(scoped(actor, select(Alarm.id)), f, actor)
    total = await db.scalar(select(func.count()).select_from(base.subquery()))

    q = apply_filters(scoped(actor, select(Alarm, Organization.name, Organization.code, Connector.name, User.display_name)
                             .join(Organization, Organization.id == Alarm.organization_id)
                             .join(Connector, Connector.id == Alarm.connector_id)
                             .outerjoin(User, User.id == Alarm.owner_id)), f, actor)
    if sort == "priority":
        keys = (Alarm.severity_rank, Alarm.created_at, Alarm.id)
    else:
        keys = (Alarm.created_at, Alarm.id)
    if cursor:
        values = decode_cursor(cursor)
        if len(values) != len(keys):
            raise Invalid("invalid_cursor", "The page cursor is not valid.")
        parsed = [int(values[0]), datetime.fromisoformat(values[1]), uuid.UUID(values[2])] if sort == "priority" \
            else [datetime.fromisoformat(values[0]), uuid.UUID(values[1])]
        q = q.where(tuple_(*keys) < tuple_(*parsed))
    q = q.order_by(*(k.desc() for k in keys)).limit(limit + 1)
    rows = (await db.execute(q)).all()
    more = len(rows) > limit
    rows = rows[:limit]
    out = [QueueRow(a, cn, cc, kn, on) for a, cn, cc, kn, on in rows]
    next_cursor = None
    if more and out:
        last = out[-1].alarm
        next_cursor = encode_cursor([last.severity_rank, last.created_at.isoformat(), str(last.id)] if sort == "priority"
                                    else [last.created_at.isoformat(), str(last.id)])
    return out, next_cursor, int(total or 0)


async def view_counts(db: AsyncSession, actor: Actor) -> dict[str, int]:
    out = {}
    for view in VIEWS:
        q = apply_view(scoped(actor, select(func.count(Alarm.id))), view, actor)  # type: ignore[arg-type]
        out[view] = int(await db.scalar(q) or 0)
    return out


TREND_HOURS = 24


async def trend(db: AsyncSession, actor: Actor) -> dict:
    """The queue's trend for the widgets above it: alarms received per hour in the last 24 hours (oldest first),
    alarms received and closed in that window, open alarms per severity."""
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(hours=TREND_HOURS - 1)
    hour = func.date_trunc("hour", Alarm.created_at)
    rows = dict((await db.execute(scoped(actor, select(hour, func.count(Alarm.id)))
                                  .where(Alarm.created_at >= start).group_by(hour))).all())
    by_hour = {k.astimezone(UTC).replace(tzinfo=UTC): int(v) for k, v in rows.items()}
    hours = [by_hour.get(start + timedelta(hours=i), 0) for i in range(TREND_HOURS)]
    closed = await db.scalar(scoped(actor, select(func.count(Alarm.id)))
                             .where(Alarm.state == "closed", Alarm.closed_at >= start))
    sev = dict((await db.execute(scoped(actor, select(Alarm.severity, func.count(Alarm.id)))
                                 .where(Alarm.state.in_(OPEN_STATES)).group_by(Alarm.severity))).all())
    return {"received_by_hour": hours, "received_24h": sum(hours), "closed_24h": int(closed or 0),
            "open_by_severity": {s: int(sev.get(s, 0)) for s in ("critical", "high", "medium", "low")}}


async def severity_counts(db: AsyncSession, actor: Actor, f: Filters) -> dict[str, int]:
    """Alarms per severity with every filter applied except severity (the counts of the severity menu)."""
    f = replace(f, severity=None)
    q = apply_filters(scoped(actor, select(Alarm.severity, func.count(Alarm.id))), f, actor).group_by(Alarm.severity)
    rows = dict((await db.execute(q)).all())
    return {sev: int(rows.get(sev, 0)) for sev in ("critical", "high", "medium", "low")}


async def get_alarm(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, *, for_update: bool = False) -> Alarm:
    q = scoped(actor, select(Alarm).where(Alarm.id == alarm_id))
    if for_update:
        q = q.with_for_update()
    alarm = await db.scalar(q)
    if alarm is None:
        raise NotFound("alarm_not_found", "Alarm not found.")
    return alarm
