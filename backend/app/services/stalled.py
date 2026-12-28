"""Stalled ownership: alarms taken in charge but left untouched by their owner.

The *Stalled* queue view is computed live from `owner_active_at` and the tenant's `stalled_warn_hours`; this module
only does the optional automatic release, off by default (`stalled_release_hours` = 0). When on, an alarm untouched
for that many hours goes back to unassigned so another analyst picks it up.
"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import charge
from app.cases.locks import lock_cases
from app.models import Alarm, JournalEntry, Tenant
from app.services import audit
from app.services.context import system_actor


async def release_stalled(db: AsyncSession) -> dict:
    """Release owned, in-charge alarms left untouched past each tenant's release threshold. Returns how many."""
    now = datetime.now(UTC)
    released = 0
    tenants = (await db.execute(select(Tenant.id, Tenant.stalled_release_hours)
                                .where(Tenant.stalled_release_hours > 0, Tenant.status == "active"))).all()
    for tenant_id, release_hours in tenants:
        cutoff = now - timedelta(hours=release_hours)
        stalled = (Alarm.tenant_id == tenant_id, Alarm.state == "acknowledged", Alarm.owner_id.isnot(None),
                   func.coalesce(Alarm.owner_active_at, Alarm.acknowledged_at) < cutoff)
        await lock_cases(db, (await db.scalars(select(Alarm.case_id).where(*stalled, Alarm.case_id.is_not(None)))).all())
        rows = (await db.scalars(select(Alarm).where(*stalled)
            # All before the first audit record (app/cases/locks.py); one being worked on now is not stalled.
            .order_by(Alarm.id).with_for_update(skip_locked=True))).all()
        for alarm in rows:
            idle_h = int((now - (alarm.owner_active_at or alarm.acknowledged_at or now)).total_seconds() // 3600)
            previous = alarm.owner_id
            # Conditional: only if still owned and in charge (an analyst may have acted meanwhile).
            res = await db.execute(update(Alarm).where(Alarm.id == alarm.id, Alarm.owner_id == previous,
                                                       Alarm.state == "acknowledged", Alarm.version == alarm.version)
                                   .values(owner_id=None, state="new", owner_active_at=None, version=Alarm.version + 1,
                                           updated_at=now).execution_options(synchronize_session=False))
            if res.rowcount != 1:
                continue
            await db.refresh(alarm)
            db.add(JournalEntry(alarm_id=alarm.id, tenant_id=tenant_id, author_id=None, author_label="system",
                                type="assignment", body=f"Released to the queue: untouched for {idle_h}h",
                                details={"event": "stalled_released", "idle_hours": idle_h, "from_owner": str(previous)}))
            await audit.record(db, system_actor(), "alarm.ownership.released_stalled", tenant_id=tenant_id,
                               target_type="alarm", target_id=alarm.id,
                               target_label=(alarm.external_ref or "") + " " + alarm.title[:200],
                               changes={"idle_hours": idle_h, "from_owner": str(previous)})
            await charge.align_of(db, alarm)  # the case goes back to the queue whole
            released += 1
    if released:
        await db.commit()
    return {"released": released}
