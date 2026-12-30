"""The data behind the analyses of a case's alarms, for the verdict check. The verdict of a case rests on what the
investigation of each alarm concluded, in words: the checker also reads the results those words come from, so that a
conclusion that says more than its rows is found. Only the steps that the alarm's own verdict cites."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.investigation.verdict_check import cited
from app.models import AiRun, InvestigationStep

KINDS = ("query", "lookup")


async def behind(db: AsyncSession, analyses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The steps cited by the verdicts of these analyses (the data of the case's `analysis` steps), each with the alarm it
    is of. They have no number of this investigation: `seq` is None, so none is taken for one of its own."""
    names = {uuid.UUID(a["run_id"]): a.get("ref") or a.get("title") for a in analyses if a.get("run_id")}
    if not names:
        return []
    out: list[dict[str, Any]] = []
    for run in (await db.scalars(select(AiRun).where(AiRun.id.in_(list(names))).order_by(AiRun.created_at))).all():
        wanted = cited((run.result or {}).get("verdict") or {})
        if not wanted:
            continue
        rows = (await db.execute(select(InvestigationStep.seq, InvestigationStep.kind, InvestigationStep.status,
                                        InvestigationStep.data).join(AiRun, AiRun.id == InvestigationStep.run_id).where(
            AiRun.investigation_id == run.investigation_id, InvestigationStep.seq.in_(wanted),
            InvestigationStep.kind.in_(KINDS), InvestigationStep.status == "ok").order_by(InvestigationStep.seq))).all()
        out += [{"seq": None, "of_alarm": names[run.id], "alarm_step": seq, "kind": kind, "status": status,
                 "data": data or {}} for seq, kind, status, data in rows]
    return out


async def searched(db: AsyncSession, run: AiRun) -> dict[int, str]:
    """The period that each query of an investigation covered, by its step: a count found by it is of that period only."""
    rows = (await db.execute(select(InvestigationStep.seq, InvestigationStep.data["start"].astext,
                                    InvestigationStep.data["end"].astext).join(
        AiRun, AiRun.id == InvestigationStep.run_id).where(
        AiRun.investigation_id == run.investigation_id, InvestigationStep.kind == "query",
        InvestigationStep.status == "ok"))).all()
    return {seq: f"{_minute(start)} to {_minute(end)} UTC" for seq, start, end in rows if start and end}


def _minute(iso: str) -> str:
    return iso[:16].replace("T", " ")


def periods(steps: Any, by_step: dict[int, str]) -> list[str]:
    """The distinct periods of these steps, in their order."""
    return list(dict.fromkeys(by_step[n] for n in steps or [] if n in by_step))[:4]


def with_period(finding: Any, steps: Any, by_step: dict[int, str]) -> str:
    """A finding with the periods searched for it, written by Nexum: never left to the model to remember."""
    text = str(finding or "")
    found = periods(steps, by_step)
    return f"{text} [searched: {'; '.join(found)}]" if text and found else text
