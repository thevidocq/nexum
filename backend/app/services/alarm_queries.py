"""Reading alarms: the queue (views, filters, keyset pagination) and single alarms, always within the actor's scope."""

import base64
import json
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import Select, and_, case, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.ai import standing
from app.core.errors import Invalid, NotFound
from app.domain.alarm_states import OPEN_STATES
from app.models import AiRun, Alarm, AlarmEntity, Case, Connector, Organization, User
from app.services import list_order
from app.services.context import Actor
from app.services.list_order import Key

View = Literal["awaiting", "needs_analyst", "failed", "running", "open", "unassigned", "mine", "stalled",
               "waiting_organization", "escalated", "closed_recent", "all"]
# awaiting, needs_analyst, failed, running: by the alarm's latest investigation (a verdict to approve, a verdict that
# leaves work to an analyst, no verdict because the investigation failed or was stopped,
# an investigation in progress); the others by the alarm's state and owner.
VIEWS: tuple[str, ...] = ("awaiting", "needs_analyst", "failed", "running", "open", "unassigned", "mine", "stalled",
              "waiting_organization",
                          "escalated", "closed_recent")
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
    related_to: uuid.UUID | None = None  # alarms related to this one (see related_condition)
    since: datetime | None = None  # time range on detected_at (the source's creation time, else the arrival)
    until: datetime | None = None


def detected_at():
    """When the alarm happened: its creation in the source, else its arrival in Nexum (index ix_alarms_detected)."""
    return func.coalesce(Alarm.source_created_at, Alarm.created_at)


Occurrence = aliased(Alarm)  # an alarm that repeats another (its series' original)


async def occurrence_counts(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, datetime]]:
    """For the series among the given alarms: how many occurrences repeat each, and when the last one arrived."""
    if not ids:
        return {}
    original = aliased(Alarm)
    rows = (await db.execute(select(Alarm.duplicate_of, func.count(Alarm.id), func.max(Alarm.created_at))
                             .join(original, original.id == Alarm.duplicate_of)
                             .where(Alarm.duplicate_of.in_(ids), Alarm.organization_id == original.organization_id)
                             .group_by(Alarm.duplicate_of))).all()
    return {r[0]: (int(r[1]), r[2]) for r in rows}


async def occurrences(db: AsyncSession, alarm: Alarm) -> list[Alarm]:
    """The alarms that repeat this one, oldest first (the tenant and organization are the alarm's)."""
    return list((await db.scalars(select(Alarm).where(Alarm.duplicate_of == alarm.id, Alarm.tenant_id == alarm.tenant_id,
                                                      Alarm.organization_id == alarm.organization_id)
                                  .order_by(Alarm.created_at))).all())


def scoped(actor: Actor, q: Select) -> Select:
    """Tenant (row-level security does it too) and organization scope."""
    q = q.where(Alarm.tenant_id == actor.tenant_id)
    scope = actor.organization_scope()
    if scope is not None:
        q = q.where(Alarm.organization_id.in_(scope))
    return q


def in_organizations(q: Select, organization_id: list[uuid.UUID] | None) -> Select:
    """The queue's organization filter, on top of the user's scope (`scoped`)."""
    return q.where(Alarm.organization_id.in_(organization_id)) if organization_id else q


def like_pattern(value: str) -> str:
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def matching(actor: Actor, term: str, *, titles: bool) -> Select:
    """The ids of the tenant's alarms that a search finds (`search_alarms`, migration 0055): by reference of the source, with
    or without the `#` it is written with ("1441" finds "#1441"), of theirs or of one of their occurrences; by a part of an
    entity value; `titles`: of the title too."""
    return select(func.search_alarms(actor.tenant_id, term, like_pattern(term), titles).column_valued("found"))


def latest_run(column, alarm=Alarm):
    """A column of the investigation that stands, for the alarm or the case of the outer query."""
    return (select(column).where(standing.of_row(alarm), AiRun.kind == "investigation", standing.counts())
            .order_by(AiRun.created_at.desc()).limit(1).correlate(alarm).scalar_subquery())


def in_view(view: View, actor: Actor, stalled_cutoff: datetime | None, status, review_state) -> list:
    """The conditions of a view. `status`, `review_state`: those of the investigation that stands."""
    open_ = Alarm.state.in_(OPEN_STATES)
    if view in ("awaiting", "needs_analyst"):  # with a verdict: a failed investigation has its own view
        return [open_, review_state == view, status == "succeeded"]
    if view == "failed":
        return [open_, status == "failed"]
    if view == "running":
        return [open_, status.in_(("queued", "running"))]
    if view == "open":
        return [open_]
    if view == "unassigned":
        return [open_, Alarm.owner_id.is_(None)]
    if view == "mine":
        return [open_, Alarm.owner_id == actor.user_id]
    if view == "stalled":
        # Owned, in charge, untouched by the owner since the cutoff. No cutoff (feature off): nothing is stalled.
        if stalled_cutoff is None:
            return [Alarm.id.is_(None)]
        return [Alarm.state == "acknowledged", Alarm.owner_id.isnot(None),
                func.coalesce(Alarm.owner_active_at, Alarm.acknowledged_at) < stalled_cutoff]
    if view == "waiting_organization":
        return [Alarm.state == "waiting_organization"]
    if view == "escalated":
        return [Alarm.state == "escalated"]
    if view == "closed_recent":
        return [Alarm.state == "closed", Alarm.closed_at >= datetime.now(UTC) - CLOSED_RECENT]
    return []


def apply_view(q: Select, view: View, actor: Actor, stalled_cutoff: datetime | None = None) -> Select:
    # A series is one row: the alarms that repeat another (`duplicate_of`) are its occurrences, shown on its page.
    return q.where(Alarm.duplicate_of.is_(None),
                   *in_view(view, actor, stalled_cutoff, latest_run(AiRun.status), latest_run(AiRun.review_state)))


def apply_filters(q: Select, f: Filters, actor: Actor, stalled_cutoff: datetime | None = None) -> Select:
    q = apply_view(q, f.view, actor, stalled_cutoff)
    if f.severity:
        q = q.where(Alarm.severity.in_(f.severity))
    if f.state:
        q = q.where(Alarm.state.in_(f.state))
    q = in_organizations(q, f.organization_id)
    if f.connector_id:
        q = q.where(Alarm.connector_id.in_(f.connector_id))
    if f.owner_id:
        q = q.where(Alarm.owner_id == f.owner_id)
    if f.since:
        q = q.where(detected_at() >= f.since)
    if f.until:
        q = q.where(detected_at() < f.until)
    if f.q:
        q = q.where(Alarm.id.in_(matching(actor, f.q.strip(), titles=True)))
    if f.related_to:
        q = q.where(related_condition(f.related_to))
    return q


RELATED_DAYS = 30


def _keys_of(alarm_id: uuid.UUID) -> Select:
    mine = aliased(AlarmEntity)
    return select(mine.key_full).where(mine.alarm_id == alarm_id)


def related_condition(alarm_id: uuid.UUID):
    """Alarms related to an alarm: same organization, created in the last RELATED_DAYS days, and at least one entity
    with the same value (`key_full`: letter case and the domain before an account ignored; indexed). Pure SQL, so the
    queue filter and the alarm page agree."""
    source = aliased(Alarm)
    return and_(
        Alarm.id != alarm_id,
        Alarm.organization_id == select(source.organization_id).where(source.id == alarm_id).scalar_subquery(),
        Alarm.created_at >= datetime.now(UTC) - timedelta(days=RELATED_DAYS),
        Alarm.id.in_(select(AlarmEntity.alarm_id).where(AlarmEntity.key_full.in_(_keys_of(alarm_id)))),
    )


async def related(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, limit: int) -> tuple[list[tuple[Alarm, list[str]]], int]:
    """The alarms related to one alarm, open ones first, then by severity and newest; with the entity types
    they share with it. Returns the first `limit` and the total."""
    alarm = await get_alarm(db, actor, alarm_id)
    cond = related_condition(alarm.id)
    total = await db.scalar(scoped(actor, select(func.count(Alarm.id))).where(cond))
    open_first = case((Alarm.state.in_(OPEN_STATES), 0), else_=1)
    rows = list((await db.scalars(scoped(actor, select(Alarm)).where(cond)
                                  .order_by(open_first, Alarm.severity_rank.desc(), Alarm.created_at.desc())
                                  .limit(limit))).all())
    shared: dict[uuid.UUID, list[str]] = {r.id: [] for r in rows}
    if rows:
        pairs = (await db.execute(select(AlarmEntity.alarm_id, AlarmEntity.type).distinct()
                                  .where(AlarmEntity.alarm_id.in_(list(shared)),
                                         AlarmEntity.key_full.in_(_keys_of(alarm.id)))
                                  .order_by(AlarmEntity.type))).all()
        for aid, typ in pairs:
            shared[aid].append(typ)
    return [(r, shared[r.id]) for r in rows], int(total or 0)


def encode_cursor(values: list) -> str:
    return base64.urlsafe_b64encode(json.dumps(values, default=str).encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> Any:
    try:
        return json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
    except (ValueError, RecursionError) as exc:
        raise Invalid("invalid_cursor", "The page cursor is not valid.") from exc


@dataclass
class QueueRow:
    alarm: Alarm
    organization_name: str
    organization_code: str
    connector_name: str
    owner_name: str | None


def _order(sort: str) -> list[Key]:
    """The keys of the queue's order: the column, then the newest first."""
    column, desc = list_order.parse(sort, list_order.ALARM_COLUMNS)
    if column == "severity":
        keys = [Key(Alarm.severity_rank, desc, int)]
    elif column == "id":
        keys = list_order.reference(Alarm.external_ref, desc)
    elif column == "title":
        keys = [Key(list_order.text(Alarm.title), desc)]
    elif column == "case":
        number = select(Case.number).where(Case.id == Alarm.case_id).correlate(Alarm).scalar_subquery()
        keys = list_order.values(number, desc, int)
    elif column == "verdict":
        keys = list_order.verdict(Alarm, desc)
    elif column == "state":
        keys = list_order.state(Alarm, desc)
    elif column == "owner":
        name = select(User.display_name).where(User.id == Alarm.owner_id).correlate(Alarm).scalar_subquery()
        keys = list_order.values(list_order.text(name), desc)
    else:  # the smallest age is the latest detection
        keys = [Key(detected_at(), not desc, datetime)]
    return [*keys, Key(Alarm.created_at, True, datetime), Key(Alarm.id, True, uuid.UUID)]


async def list_alarms(db: AsyncSession, actor: Actor, f: Filters, sort: str, cursor: str | None,
                      limit: int) -> tuple[list[QueueRow], str | None, int | None]:
    """A page of the queue, the cursor of the next one and, with the first, how many there are."""
    cutoff = await stalled_cutoff_for(db, actor) if f.view == "stalled" else None
    total = None
    if not cursor:
        base = apply_filters(scoped(actor, select(Alarm.id)), f, actor, cutoff)
        total = int(await db.scalar(select(func.count()).select_from(base.subquery())) or 0)

    keys = _order(sort)
    q = apply_filters(scoped(actor, select(Alarm.id, *(k.expression for k in keys))), f, actor, cutoff)
    if cursor:
        q = q.where(list_order.after(keys, decode_cursor(cursor)))
    page = (await db.execute(q.order_by(*list_order.ordering(keys)).limit(limit + 1))).all()
    more = len(page) > limit
    page = page[:limit]
    # The whole rows and their names for the page alone, not for every alarm the filters match.
    found = {r[0].id: QueueRow(*r) for r in (await db.execute(
        select(Alarm, Organization.name, Organization.code, Connector.name, User.display_name)
        .join(Organization, Organization.id == Alarm.organization_id)
        .join(Connector, Connector.id == Alarm.connector_id)
        .outerjoin(User, User.id == Alarm.owner_id).where(Alarm.id.in_([r[0] for r in page])))).all()} if page else {}
    next_cursor = encode_cursor([list_order.written(v) for v in page[-1][1:]]) if more else None
    return [found[r[0]] for r in page if r[0] in found], next_cursor, total


async def stalled_cutoff_for(db: AsyncSession, actor: Actor) -> datetime | None:
    """The time before which an owned alarm's last owner activity means it is stalled, from the tenant setting
    (0 hours = feature off = None)."""
    from app.models import Tenant
    hours = await db.scalar(select(Tenant.stalled_warn_hours).where(Tenant.id == actor.tenant_id))
    return datetime.now(UTC) - timedelta(hours=hours) if hours else None


async def view_counts(db: AsyncSession, actor: Actor, f: Filters) -> dict[str, int]:
    """The alarms of every view with the queue's other filters applied: what choosing the view would list."""
    cutoff = await stalled_cutoff_for(db, actor)
    # One pass for those of the open alarms: the filters (a search above all) cost far more than telling the views apart.
    # The others, on every alarm there ever was, are plain counts: their investigations say nothing here.
    run = (select(AiRun.status, AiRun.review_state)
           .where(standing.of_row(Alarm), AiRun.kind == "investigation", standing.counts())
           .order_by(AiRun.created_at.desc()).limit(1).correlate(Alarm).lateral())
    past: tuple[View, ...] = ("closed_recent", "all")
    open_ = tuple(v for v in VIEWS if v not in past)
    counted = [func.count(Alarm.id).filter(true(), *in_view(v, actor, cutoff, run.c.status, run.c.review_state)).label(v)
               for v in open_]
    now = apply_filters(scoped(actor, select(*counted).select_from(Alarm).outerjoin(run, true())
                               .where(Alarm.state.in_(OPEN_STATES))), replace(f, view="all"), actor).subquery()
    whole = [apply_filters(scoped(actor, select(func.count(Alarm.id))), replace(f, view=v), actor).scalar_subquery().label(v)
             for v in past]
    return {v: int(n) for v, n in (await db.execute(select(now, *whole))).mappings().one().items()}


TREND_HOURS = 24


async def trend(db: AsyncSession, actor: Actor, organization_id: list[uuid.UUID] | None = None) -> dict:
    """The queue's trend for the widgets above it: alarms received per hour in the last 24 hours (oldest first),
    alarms received and closed in that window, open alarms per severity; of the given organizations only, when the
    queue is filtered by some."""
    def base(*columns) -> Select:
        return in_organizations(scoped(actor, select(*columns)), organization_id)

    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(hours=TREND_HOURS - 1)
    hour = func.date_trunc("hour", Alarm.created_at)
    rows = dict((await db.execute(base(hour, func.count(Alarm.id))
                                  .where(Alarm.created_at >= start).group_by(hour))).all())
    by_hour = {k.astimezone(UTC).replace(tzinfo=UTC): int(v) for k, v in rows.items()}
    hours = [by_hour.get(start + timedelta(hours=i), 0) for i in range(TREND_HOURS)]
    closed = await db.scalar(base(func.count(Alarm.id))
                             .where(Alarm.state == "closed", Alarm.closed_at >= start))
    sev = dict((await db.execute(base(Alarm.severity, func.count(Alarm.id))
                                 .where(Alarm.state.in_(OPEN_STATES), Alarm.duplicate_of.is_(None))
                                 .group_by(Alarm.severity))).all())
    return {"received_by_hour": hours, "received_24h": sum(hours), "closed_24h": int(closed or 0),
            "open_by_severity": {s: int(sev.get(s, 0)) for s in ("critical", "high", "medium", "low")}}


async def severity_counts(db: AsyncSession, actor: Actor, f: Filters) -> dict[str, int]:
    """Alarms per severity with every filter applied except severity (the counts of the severity menu)."""
    f = replace(f, severity=None)
    cutoff = await stalled_cutoff_for(db, actor) if f.view == "stalled" else None
    q = apply_filters(scoped(actor, select(Alarm.severity, func.count(Alarm.id))), f, actor, cutoff).group_by(Alarm.severity)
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
