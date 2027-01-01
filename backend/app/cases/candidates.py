"""The cases an analyst can add an alarm to (*Add to a case*, on the page of the alarm): those of its organization, first the
ones that share something with it, and what. The analyst decides: nothing is proposed as the same attack here."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import service
from app.cases.keys import entities_of, sharing
from app.models import Alarm
from app.services.alarm_queries import get_alarm
from app.services.context import Actor

LISTED = 20  # a list to choose from; the search finds the others


async def candidates(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, q: str | None = None) -> dict[str, Any]:
    """Without a search: the cases tied to the alarm, closed ones too, then the newest open ones. With it: what the cases
    list finds in the organization, open or closed. `shared`: the values in common, as written in the case. `more`:
    there are others, for the search to find."""
    alarm = await get_alarm(db, actor, alarm_id)
    ties = await _ties(db, alarm)
    term = (q or "").strip()
    filters: dict[str, Any] = {"organization_id": [alarm.organization_id]}
    if term:
        filters["q"] = term
    found = await service.list_cases(db, actor, view="all" if term else "open", limit=LISTED + 1, **filters)
    if not term and ties:
        tied = await service.list_cases(db, actor, view="all", limit=LISTED, ids=list(ties), **filters)
        found = [*tied, *(row for row in found if row[0].id not in ties)]
    found = [row for row in found if row[0].id != alarm.case_id]
    # Stable: among those with as much in common, the order of the list (the newest first); an open one before a closed one.
    found.sort(key=lambda row: (-len(ties.get(row[0].id, [])), row[0].state == "closed"))
    return {"more": len(found) > LISTED, "items": [
        {**service.view(case, org, alarms), "shared": ties.get(case.id, [])} for case, org, alarms in found[:LISTED]]}


async def _ties(db: AsyncSession, alarm: Alarm) -> dict[uuid.UUID, list[dict[str, str]]]:
    """The cases with an alarm that shares an account, a host or an indicator with this one, by the rules of the grouping
    (values found in too many detections say nothing), each with what it shares."""
    mine = (await entities_of(db, [alarm.id])).get(alarm.id, [])
    others = await sharing(db, mine, Alarm.organization_id == alarm.organization_id, Alarm.tenant_id == alarm.tenant_id,
                           Alarm.case_id.is_not(None), Alarm.id != alarm.id) if mine else {}
    if not others:
        return {}
    out: dict[uuid.UUID, dict[str, dict[str, str]]] = {}
    for alarm_id, case_id in (await service.cases_of_alarms(db, list(others))).items():
        for label in others[alarm_id]:
            type_, value = label.split(": ", 1)
            out.setdefault(case_id, {}).setdefault(f"{type_}:{value.lower()}", {"type": type_, "value": value})
    return {case_id: list(values.values()) for case_id, values in out.items()}


__all__ = ["candidates", "LISTED"]
