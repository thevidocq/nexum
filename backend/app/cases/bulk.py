"""Actions on several cases at once (the selection of the case list): the same as on a selection of alarms.

A case has no owner, state or outcome of its own: assigning or closing it acts on its open alarms. The alarms that repeat
another one follow it, so they are not acted on. An investigation of a case is its lead alarm's."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import service
from app.cases.locks import lock_cases, lock_series
from app.core.errors import AppError, Invalid
from app.domain.alarm_states import OPEN_STATES
from app.investigation import service as investigations
from app.models import AiRun, Alarm
from app.services import alarms
from app.services.context import Actor


async def act(db: AsyncSession, actor: Actor, action: str, case_ids: list[uuid.UUID], *, user_id: uuid.UUID | None = None,
              outcome: str | None = None, note: str = "") -> tuple[int, dict[str, str]]:
    """Assign or close the cases. Each one whole or not at all: if one of its alarms cannot be acted on, the case is
    skipped with the reason and the others go ahead. The caller commits."""
    done, skipped = 0, {}
    await lock_cases(db, case_ids)  # all of them first, in one order (app/cases/locks.py), then their alarms
    await lock_series(db, (await db.scalars(select(Alarm.id).where(Alarm.case_id.in_(case_ids)))).all())
    for case_id in dict.fromkeys(case_ids):
        try:
            async with db.begin_nested():
                case = await service.get_case(db, actor, case_id)
                open_alarms = (await db.scalars(
                    select(Alarm.id).where(Alarm.case_id == case.id, Alarm.state.in_(OPEN_STATES),
                                           Alarm.duplicate_of.is_(None))
                    # The lead last: the last alarm closed leads a closed case, which keeps its investigation's verdict.
                    .order_by(Alarm.id == case.lead_alarm_id, Alarm.id))).all()
                if not open_alarms:
                    raise Invalid("case_closed", "The case has no open alarms.")
                for alarm_id in open_alarms:
                    await alarms.act(db, actor, action, alarm_id, user_id=user_id, outcome=outcome, note=note)
            done += 1
        except AppError as exc:
            skipped[str(case_id)] = exc.code
    return done, skipped


async def investigate(db: AsyncSession, actor: Actor, case_ids: list[uuid.UUID]) -> tuple[list[AiRun], dict[str, str]]:
    """Start the investigation of each case's lead alarm. Returns the runs and {case id: error code} for the skipped."""
    leads: dict[uuid.UUID, uuid.UUID] = {}
    skipped: dict[str, str] = {}
    for case_id in dict.fromkeys(case_ids):
        try:
            case = await service.get_case(db, actor, case_id)
            if case.lead_alarm_id is None:
                raise Invalid("case_closed", "The case has no open alarms.")
            leads[case.lead_alarm_id] = case.id
        except AppError as exc:
            skipped[str(case_id)] = exc.code
    started, refused = await investigations.start_many(db, actor, list(leads))
    return started, skipped | {str(leads[uuid.UUID(a)]): code for a, code in refused.items()}
