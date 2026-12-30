"""One lock order for the case model: case rows first, in id order, then alarm rows, in id order, then the runs of their
investigations (a decision on a verdict, its end, and what moves it between a case and an alarm).

The audit chain comes last: it is one lock for the tenant, held from a transaction's first audit record to its end,
so every alarm a writer changes is locked before that record.

Every writer that changes both (grouping, chains, join, merge, detach, add, approval) takes its cases first, then
its alarms, so two writers never wait on each other in a cycle (a deadlock Postgres would break by failing one).
A writer that must learn which cases it touches from the alarms reads them without a lock, locks those cases,
then locks and reads the alarms again; an alarm that moved to another case meanwhile is left for the next pass.
"""

import uuid
from collections.abc import Iterable

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Alarm, Case


async def lock_cases(db: AsyncSession, ids: Iterable[uuid.UUID | None]) -> set[uuid.UUID]:
    """Lock the cases in id order; returns those that exist. FOR NO KEY UPDATE: writers of a case wait on each other,
    but a row that only refers to the case (an alarm joining it, a proposal, a run) is never blocked by it."""
    wanted = sorted({i for i in ids if i is not None})
    if not wanted:
        return set()
    return set((await db.scalars(select(Case.id).where(Case.id.in_(wanted)).order_by(Case.id)
                                 .with_for_update(key_share=True))).all())


async def cases_of(db: AsyncSession, alarm_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """The cases the alarms are in now (no lock: lock them, then lock and re-read the alarms)."""
    ids = list(alarm_ids)
    if not ids:
        return set()
    return {c for c in (await db.scalars(select(Alarm.case_id).where(Alarm.id.in_(ids)))).all() if c is not None}


async def alarms_in(db: AsyncSession, case_ids: Iterable[uuid.UUID]) -> list[uuid.UUID]:
    """The alarms of these cases, to lock them (`lock_series`) once the cases are."""
    return list((await db.scalars(select(Alarm.id).where(Alarm.case_id.in_(list(case_ids))))).all())


async def lock_with_case(db: AsyncSession, alarm_id: uuid.UUID, case_id: uuid.UUID | None = None,
                         others: Iterable[uuid.UUID] = ()) -> None:
    """The alarm, `others` and their cases, with all the alarms of those (and `case_id`): before a run of theirs is
    decided or ended. The caller reads what it had read before again."""
    ids = [alarm_id, *others]
    held = await lock_cases(db, [case_id, *await cases_of(db, ids)])
    await lock_series(db, [*ids, *await alarms_in(db, held)])


async def lock_rows(db: AsyncSession, ids: Iterable[uuid.UUID]) -> None:
    """Lock the alarms in id order without reading them (a caller that reads each one later)."""
    wanted = sorted(set(ids))
    if wanted:
        await db.execute(select(Alarm.id).where(Alarm.id.in_(wanted)).order_by(Alarm.id).with_for_update())


async def lock_series(db: AsyncSession, ids: Iterable[uuid.UUID]) -> None:
    """Lock the alarms and those that repeat them, in id order, before the first audit record: the audit chain is one
    lock for the tenant, so a writer that holds it must not wait for an alarm (its holder may be waiting for the chain)."""
    wanted = set(ids)
    if wanted:
        await lock_rows(db, (await db.scalars(select(Alarm.id).where(
            or_(Alarm.id.in_(wanted), Alarm.duplicate_of.in_(wanted))))).all())


async def lock_alarms(db: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Alarm]:
    """Lock the alarms, with those that repeat them (they join and leave a case with them), and read them again."""
    ids = set(ids)
    await lock_series(db, ids)
    rows = (await db.scalars(select(Alarm).where(Alarm.id.in_(ids)).order_by(Alarm.id)
                             .with_for_update().execution_options(populate_existing=True))).all()
    return {a.id: a for a in rows}
