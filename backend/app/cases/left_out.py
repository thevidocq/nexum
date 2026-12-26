"""The attacks an approved verdict leaves out of its case (docs/DESIGN.md, *A case: every alarm investigated*). The
verdict is about one threat, the lead's; another attack in the same case (two alarms of a stolen account beside a failed
brute force) would leave it one alarm at a time. Those that share an account or a host go together into a case of their
own instead, and its verdict starts where the organization's investigations start on their own. An alarm alone, or that
is no attack, leaves with its own verdict to approve."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.ai import standing
from app.cases import analyses, case_runs
from app.cases.keys import IDENTITY, MACHINE, keys
from app.cases.membership import join, new_case, refresh
from app.cases.timing import event_at
from app.models import Alarm, AlarmEntity, Case
from app.services.context import Actor

ATTACK = "true_positive_malicious"
STARTED = "case_runs_started"  # in the session's `info`: the runs to hand to the workers after the commit


async def attacks(db: AsyncSession, lead: Alarm) -> set[uuid.UUID]:
    """The case's other alarms that their own investigation found an attack: read before any leaves the case."""
    return {k for k, outcome in (await analyses.outcomes(db, lead)).items() if outcome == ATTACK}


async def _together(db: AsyncSession, alarms: list[Alarm]) -> list[list[Alarm]]:
    """The alarms that share an account or a host, directly or through another of them, two or more, in time order."""
    found: dict[uuid.UUID, set] = {a.id: set() for a in alarms}
    for e in (await db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id.in_(list(found)),
                                                         AlarmEntity.type.in_((*IDENTITY, *MACHINE))))).all():
        found[e.alarm_id] |= keys(e.type, e.value)
    out: list[tuple[set, list[Alarm]]] = []
    for a in sorted(alarms, key=lambda x: (event_at(x), str(x.id))):
        mine, rest = (set(found[a.id]), [a]), []
        for subjects, members in out:
            if subjects & found[a.id]:
                mine = (mine[0] | subjects, [*members, *mine[1]])
            else:
                rest.append((subjects, members))
        out = [*rest, mine]
    return [sorted(m, key=lambda x: (event_at(x), str(x.id))) for _, m in out if len(m) > 1]


async def regroup(db: AsyncSession, case: Case, left: list[Alarm], actor: Actor | None) -> list[Case]:
    """The new cases of the attacks that left `case`, in the caller's transaction (their series already locked)."""
    if len(left) < 2:
        return []
    rules = (await ai_settings.resolve(db, case.tenant_id, case.organization_id)).values["correlation"]
    if not rules["enabled"] or not rules["grouping"]:
        return []
    made: list[Case] = []
    for alarms in await _together(db, left):
        new = await new_case(db, alarms[0], reason="grouping", continues=case, actor=actor)
        for a in alarms:
            await join(db, new, a, status="to_verify", reason="grouping")
        await refresh(db, new)
        run_id = await case_runs.request_verdict(db, new)
        # Decided with the case again. The lead's own verdict stays the one to decide until the case has its own.
        await standing.hold(db, [a.id for a in alarms if a.id != new.lead_alarm_id])
        if run_id:
            db.info.setdefault(STARTED, []).append(run_id)
        made.append(new)
    return made


def started(db: AsyncSession) -> list[uuid.UUID]:
    """The runs `regroup` made in this session, once: the caller hands them to the workers after its commit."""
    return db.info.pop(STARTED, [])
