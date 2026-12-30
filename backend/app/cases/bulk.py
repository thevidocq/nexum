"""Actions on several cases at once (the selection of the case list): the same as on a selection of alarms.

Each case as from its page (app.cases.actions)."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import actions
from app.cases.locks import alarms_in, lock_cases, lock_series
from app.core.errors import AppError
from app.core.permissions import Perm
from app.investigation import service as investigations
from app.models import AiRun
from app.services.context import Actor


async def act(db: AsyncSession, actor: Actor, action: str, case_ids: list[uuid.UUID], *, user_id: uuid.UUID | None = None,
              outcome: str | None = None, note: str = "") -> tuple[int, dict[str, str]]:
    """Assign or close the cases. Each one whole or not at all: if one of its alarms cannot be acted on, the case is
    skipped with the reason and the others go ahead. The caller commits."""
    done, skipped = 0, {}
    await lock_cases(db, case_ids)  # all of them first, in one order (app/cases/locks.py), then their alarms
    await lock_series(db, await alarms_in(db, case_ids))
    for case_id in dict.fromkeys(case_ids):
        try:
            async with db.begin_nested():  # a failure rolls back only this case, never the whole batch
                case_action = "take" if action == "assign" and user_id == actor.user_id \
                    and not actor.can(Perm.ALARM_ASSIGN_ANY) else action
                await actions.act(db, actor, case_id, case_action, user_id=user_id, outcome=outcome, note=note or "")
            done += 1
        except AppError as exc:
            skipped[str(case_id)] = exc.code
    return done, skipped


async def investigate(db: AsyncSession, actor: Actor, case_ids: list[uuid.UUID]) -> tuple[list[AiRun], dict[str, str]]:
    """Start the investigation of each case. Returns the runs and {case id: error code} for the skipped."""
    started: list[AiRun] = []
    skipped: dict[str, str] = {}
    await lock_cases(db, case_ids)
    for case_id in dict.fromkeys(case_ids):
        try:
            async with db.begin_nested():
                started.append((await investigations.start_case(db, actor, case_id))[0])
        except AppError as exc:
            skipped[str(case_id)] = exc.code
    return started, skipped
