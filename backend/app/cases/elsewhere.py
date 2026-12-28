"""The same attack in another case (docs/DESIGN.md, *The page of a case*): the verdict of a case can say that it is made worse
by an alarm that is in another one. Two cases of one attack are what an analyst has to see first, to merge them."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import standing
from app.cases.membership import alarm_label, case_label
from app.domain.alarm_states import OPEN_STATES
from app.models import Alarm, Case

UNDECIDED = ("awaiting", "needs_analyst")


def _ids(verdict: dict[str, Any]) -> set[uuid.UUID]:
    """The alarms the verdict ties to its attack, wherever they are."""
    named = [*((verdict.get("severity") or {}).get("incidents") or []), *((verdict.get("chain") or {}).get("alarms") or [])]
    out: set[uuid.UUID] = set()
    for x in named:
        try:
            out.add(uuid.UUID(str(x.get("alarm_id"))))
        except ValueError:
            continue
    return out


async def same_attack(db: AsyncSession, case: Case) -> list[dict[str, Any]]:
    """The other open cases of the organization with open alarms that the verdict still to decide ties to its attack."""
    run = await standing.latest(db, case_id=case.id)
    if run is None or run.review_state not in UNDECIDED:
        return []
    ids = _ids((run.result or {}).get("verdict") or {})
    if not ids:
        return []
    rows = (await db.execute(select(Case, Alarm).join(Alarm, Alarm.case_id == Case.id).where(
        Alarm.id.in_(ids), Alarm.state.in_(OPEN_STATES), Case.id != case.id, Case.organization_id == case.organization_id)
        .order_by(Case.number, Alarm.first_event_at))).tuples().all()
    found: dict[uuid.UUID, dict[str, Any]] = {}
    for other, alarm in rows:
        item = found.setdefault(other.id, {"case_id": str(other.id), "ref": case_label(other), "name": other.name,
                                           "subjects": other.subjects or [], "version": other.version, "alarms": []})
        item["alarms"].append({"id": str(alarm.id), "ref": alarm_label(alarm), "title": alarm.title})
    return list(found.values())
