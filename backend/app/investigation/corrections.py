"""The classification follows the verdict. It is written before the queries, from what the alarm (or, for a case, the
investigations of its alarms) said; what the steps then show to be wrong in it is rewritten by the model, in the verdict's
`classification`. The corrected text takes the place of the first one wherever the classification is read; the first one
stays beside it (`before`), for the analyst."""

import uuid
from typing import Any

from sqlalchemy import select

from app.core.db import session_scope
from app.investigation import case_alarms, own_names
from app.investigation.verdict_text import text
from app.models import InvestigationStep

LIMITS = {"hypothesis": 2000, "rationale": 2000}


def merged(before: Any, given: Any) -> dict[str, Any]:
    """The corrections of a verdict given again: those of the one before stay, unless corrected once more."""
    before, given = (x if isinstance(x, dict) else {} for x in (before, given))
    lines = [x for v in (given, before) for x in (v.get("alarms") if isinstance(v.get("alarms"), list) else [])]
    return {**before, **{k: v for k, v in given.items() if v}, **({"alarms": lines} if lines else {})}


def of(triage: dict[str, Any] | None, given: Any, language: str) -> dict[str, Any]:
    """The corrections as stored: only of texts the classification has, and only where they differ. Of a case, the reasons
    by the alarm's id."""
    if not triage or not isinstance(given, dict):
        return {}
    given = own_names.plain(given, language)
    out: dict[str, Any] = {k: said for k, limit in LIMITS.items()
                           if triage.get(k) and (said := text(given.get(k), limit)) and said != triage[k]}
    now = {a["alarm_id"]: a.get("why") for a in triage.get("alarms") or []}
    why = {i: said for i, said in case_alarms.reasons(triage.get("alarms") or [], given.get("alarms")).items()
           if said != now.get(i)}
    return {**out, **({"alarms": why} if why else {})}


def applied(triage: dict[str, Any], fixed: dict[str, Any]) -> dict[str, Any]:
    """The classification with the corrections in it, and in `before` what was first written in their place."""
    if not fixed:
        return triage
    first = dict(triage.get("before") or {})
    out = dict(triage)
    for k in LIMITS:
        if k in fixed:
            first.setdefault(k, triage[k])
            out[k] = fixed[k]
    if why := fixed.get("alarms"):
        first["alarms"] = {**{a["alarm_id"]: a.get("why") for a in triage["alarms"] if a["alarm_id"] in why},
                           **(first.get("alarms") or {})}
        out["alarms"] = [{**a, "why": why.get(a["alarm_id"], a.get("why"))} for a in triage["alarms"]]
    return {**out, "before": first}


async def store(tenant_id: uuid.UUID, step_id: uuid.UUID, fixed: dict[str, Any]) -> None:
    """The corrections written on the classification's step, which a follow-up shares with the investigation before it."""
    async with session_scope("tenant", tenant_id) as db:
        step = await db.scalar(select(InvestigationStep).where(InvestigationStep.id == step_id).with_for_update())
        if step is not None:
            step.data = applied(step.data, fixed)
            await db.commit()
