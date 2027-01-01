"""What ties an alarm to the others of its organization, for the graph of its relations: how many alarms each of its
entities is in, and which ones. The same alarms as `related` (app.services.alarm_queries), without the occurrences of a
series: they repeat the first one."""

import uuid
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.alarm_states import OPEN_STATES
from app.models import Alarm, AlarmEntity, Case
from app.services.alarm_queries import RELATED_DAYS, get_alarm, related_condition, scoped
from app.services.context import Actor

MAX_ALARMS = 20  # drawn for one entity; the page says how many there are in all


async def _keys(db: AsyncSession, alarm_id: uuid.UUID) -> list[tuple[str, str, str]]:
    """The entities of the alarm, each with its matching key."""
    rows = await db.execute(select(AlarmEntity.type, AlarmEntity.value, AlarmEntity.key_full).distinct()
                            .where(AlarmEntity.alarm_id == alarm_id).order_by(AlarmEntity.type, AlarmEntity.value))
    return [(t, v, k) for t, v, k in rows.all()]


async def entities(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> dict[str, Any]:
    """Each entity of the alarm, with the number of other alarms it is in."""
    alarm = await get_alarm(db, actor, alarm_id)
    mine = await _keys(db, alarm.id)
    counts = dict((await db.execute(
        scoped(actor, select(AlarmEntity.key_full, func.count(func.distinct(Alarm.id))))
        .join(AlarmEntity, AlarmEntity.alarm_id == Alarm.id)
        .where(related_condition(alarm.id), Alarm.duplicate_of.is_(None), AlarmEntity.key_full.in_({k for _, _, k in mine if k}))
        .group_by(AlarmEntity.key_full))).all()) if mine else {}
    return {"days": RELATED_DAYS, "entities": [{"type": t, "value": v, "alarms": counts.get(k, 0)} for t, v, k in mine]}


async def alarms_with(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, value: str) -> dict[str, Any] | None:
    """The other alarms with one entity of this one: open first, then the most severe and the newest; each with all the
    entities the two have in common. None: the alarm has no such entity."""
    alarm = await get_alarm(db, actor, alarm_id)
    mine = await _keys(db, alarm.id)
    keys = {k for _, v, k in mine if v == value and k}
    if not keys:
        return None
    has = select(AlarmEntity.alarm_id).where(AlarmEntity.key_full.in_(keys))
    where = (related_condition(alarm.id), Alarm.duplicate_of.is_(None), Alarm.id.in_(has))
    total = await db.scalar(scoped(actor, select(func.count(Alarm.id))).where(*where))
    rows = (await db.execute(
        scoped(actor, select(Alarm, Case.number)).outerjoin(Case, Case.id == Alarm.case_id).where(*where)
        .order_by(case((Alarm.state.in_(OPEN_STATES), 0), else_=1), Alarm.severity_rank.desc(), Alarm.created_at.desc(), Alarm.id)
        .limit(MAX_ALARMS))).all()
    shared: dict[uuid.UUID, set[str]] = {a.id: set() for a, _ in rows}
    for aid, key in (await db.execute(select(AlarmEntity.alarm_id, AlarmEntity.key_full).where(
            AlarmEntity.alarm_id.in_(list(shared)), AlarmEntity.key_full.in_({k for _, _, k in mine if k})))).all():
        shared[aid].add(key)
    return {"total": int(total or 0), "items": [
        {"id": a.id, "ref": a.external_ref, "title": a.title, "severity": a.severity, "state": a.state,
         "first_event_at": a.first_event_at or a.source_created_at or a.created_at,
         "case": {"id": a.case_id, "ref": f"CASE-{number}"} if number else None,
         "shared": [{"type": t, "value": v} for t, v, k in mine if k in shared[a.id]]} for a, number in rows]}
