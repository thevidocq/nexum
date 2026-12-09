"""Starting and reading an alarm's investigations (the agent's runs and their trace)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import runs
from app.models import AiRun, InvestigationStep
from app.services.alarm_queries import get_alarm
from app.services.context import Actor


async def start(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> AiRun:
    """An investigation of the alarm by the agent; refused while another AI run of the alarm is going on."""
    return await runs.request(db, actor, alarm_id, kind="investigation")


async def list_with_steps(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> list[tuple[AiRun, list[InvestigationStep]]]:
    """The alarm's investigation runs, newest first, each with its steps in order."""
    alarm = await get_alarm(db, actor, alarm_id)
    items = list((await db.scalars(select(AiRun).where(AiRun.alarm_id == alarm.id, AiRun.kind == "investigation")
                                   .order_by(AiRun.created_at.desc()).limit(50))).all())
    steps: dict[uuid.UUID, list[InvestigationStep]] = {r.id: [] for r in items}
    if items:
        for s in await db.scalars(select(InvestigationStep).where(InvestigationStep.run_id.in_(list(steps)))
                                  .order_by(InvestigationStep.run_id, InvestigationStep.seq)):
            steps[s.run_id].append(s)
    return [(r, steps[r.id]) for r in items]
