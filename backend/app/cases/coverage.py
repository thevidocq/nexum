"""Which alarms no investigation has been about, and which were found to be something else than the verdict that closes them:
an approval or a closure says it before, and the policy never approves over it (docs/DESIGN.md, *Nothing is closed unseen*)."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.cases import analyses
from app.domain.alarm_states import OPEN_STATES
from app.models import AiRun, Alarm, Case


@dataclass(frozen=True)
class Coverage:
    """Of the open alarms of a case. Neither: the investigation of the case is about them."""
    not_analysed: frozenset[uuid.UUID]
    # The outcome of their own investigation, or of that of one like them (none: undetermined).
    found: dict[uuid.UUID, str | None]

    def against(self, outcome: str, ids: Collection[uuid.UUID]) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
        """Of the alarms that `outcome` would close: those nobody analysed, and those found to be something else."""
        return {i for i in ids if i in self.not_analysed}, {i for i in ids if i in self.found and self.found[i] != outcome}


async def of_case(db: AsyncSession, case: Case) -> Coverage:
    """An alarm is analysed by an investigation of its own, by that of one like it (`analyses.groups`) or, with those like
    the alarm its verdict is about, by the case's. The others joined at its end, were over the limit of analyses, or their
    analysis failed."""
    subject = await db.scalar(select(AiRun.alarm_id).where(
        AiRun.case_id == case.id, AiRun.kind == "investigation", AiRun.status == "succeeded",
        AiRun.review_state.is_distinct_from("rejected")).order_by(AiRun.created_at.desc()).limit(1))
    groups = await analyses.groups(db, case)
    known = await analyses.outcomes(db, case)
    missing: set[uuid.UUID] = set()
    found: dict[uuid.UUID, str | None] = {}
    for g in groups:
        ids = {a.id for a in g.alarms}
        if subject in ids:
            continue
        if g.first.id in known:
            found |= {i: known[i] for i in ids}
        else:
            missing |= ids
    return Coverage(frozenset(missing), found)


async def not_analysed(db: AsyncSession, alarms: Collection[Alarm]) -> list[Alarm]:
    """Of these alarms, the open ones that nobody analysed, where the organization uses a language model."""
    todo = [a for a in alarms if a.state in OPEN_STATES and a.duplicate_of is None]
    excluded = {o for t, o in {(a.tenant_id, a.organization_id) for a in todo}
                if (await ai_settings.resolve(db, t, o)).values["data"]["exclude_llm"]}
    todo = [a for a in todo if a.organization_id not in excluded]
    alone = [a for a in todo if a.case_id is None]
    verdicts = await analyses.verdicts(db, alone) if alone else {}
    missing = {a.id for a in alone if a.id not in verdicts}
    for case_id in {a.case_id for a in todo if a.case_id is not None}:
        case = await db.get(Case, case_id)
        if case is not None:
            missing |= (await of_case(db, case)).not_analysed
    return [a for a in todo if a.id in missing]
