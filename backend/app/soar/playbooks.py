"""SOAR playbooks of an organization, started on an alarm after the analyst's approval.

- `available` reads, from each usable SOAR integration of the alarm's organization, the playbooks it offers
  (the plugin's read operation `playbooks`).
- `request` writes the approved start in the outbox, in the analyst's transaction, with its audit record.
- `deliver` (outbox worker) starts it once through the plugin's action `run_playbook`; the answer (run id, link)
  or the failure goes to the journal and the audit. A failed start is never repeated on its own: the analyst can
  send it again (*Send again*), after checking in the SOAR that it did not start.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.connectors.contract import SOAR
from app.core.config import get_settings
from app.core.errors import Forbidden, Invalid, NotFound
from app.core.logging import bind_context, emit, emit_error
from app.integrations import instances
from app.models import Alarm, AlarmEntity, Integration, JournalEntry, OutboxItem
from app.services import audit, platform_events
from app.services.alarm_queries import get_alarm
from app.services.context import Actor, system_actor

ACTION = "run_playbook"
LIST_OPERATION = "playbooks"


def _label(alarm: Alarm) -> str:
    return ((alarm.external_ref or "") + " " + alarm.title[:200]).strip()


async def enabled(db: AsyncSession, tenant_id: uuid.UUID, organization_id: uuid.UUID) -> bool:
    """The organization's setting `playbooks.enabled` (platform → tenant → organization)."""
    return (await ai_settings.resolve(db, tenant_id, organization_id)).values["playbooks"]["enabled"]


async def _soar(db: AsyncSession, organization_id: uuid.UUID) -> list[tuple[Integration, Any]]:
    return [(i, c) for i, c in await instances.usable(db, organization_id)
            if c.manifest.type == SOAR and c.action(ACTION) is not None]


async def available(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> list[dict[str, Any]]:
    """Per SOAR integration of the alarm's organization: its playbooks, or why they could not be read."""
    alarm = await get_alarm(db, actor, alarm_id)
    if not await enabled(db, alarm.tenant_id, alarm.organization_id):
        return []
    out = []
    for inst, c in await _soar(db, alarm.organization_id):
        entry: dict[str, Any] = {"integration_id": str(inst.id), "integration": inst.name, "product": c.manifest.label,
                                 "playbooks": [], "error": None}
        try:
            records = await instances.run(db, inst, c, LIST_OPERATION, {}, purpose="playbooks")
            entry["playbooks"] = [{"id": r.id, "name": r.title or r.id, "description": r.fields.get("Description"),
                                   "url": r.url} for r in records]
        except instances.IntegrationFailed as e:
            entry["error"] = e.public
        out.append(entry)
    return out


async def _context(db: AsyncSession, alarm: Alarm, actor: Actor) -> dict[str, str]:
    entities = (await db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id == alarm.id)
                                 .order_by(AlarmEntity.id).limit(30))).all()
    return {"alarm_ref": alarm.external_ref or str(alarm.id), "alarm_title": alarm.title[:500],
            "alarm_severity": alarm.severity, "alarm_url": f"{get_settings().public_url.rstrip('/')}/alarms/{alarm.id}",
            "source_incident_id": alarm.external_id,
            "entities": "; ".join(f"{e.type}: {e.value[:200]}" for e in entities),
            "requested_by": actor.label or ""}


async def request(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, integration_id: uuid.UUID, playbook_id: str,
                  playbook_name: str) -> OutboxItem:
    """The analyst approved starting a playbook: queued in the outbox with its audit record."""
    alarm = await get_alarm(db, actor, alarm_id)
    if not await enabled(db, alarm.tenant_id, alarm.organization_id):
        raise Forbidden("playbooks_disabled", "Starting playbooks is turned off for this organization.")
    found = next(((i, c) for i, c in await _soar(db, alarm.organization_id) if i.id == integration_id), None)
    if found is None:
        raise NotFound("integration_not_found", "This SOAR integration is not available for the organization.")
    inst, c = found
    args = {"playbook": playbook_id}
    try:
        instances.check_args(c.action(ACTION), args)
    except ValueError as e:
        raise Invalid("invalid_playbook", f"Invalid playbook: {e}") from None
    name = " ".join((playbook_name or playbook_id).split())[:200]
    item = OutboxItem(tenant_id=alarm.tenant_id, alarm_id=alarm.id, integration_id=inst.id, kind="playbook_run",
                      payload={"action": ACTION, "args": args, "playbook_name": name, "product": c.manifest.label,
                               "integration": inst.name, "context": await _context(db, alarm, actor)},
                      status="pending", next_attempt_at=datetime.now(UTC), created_label=actor.label or "")
    db.add(item)
    await db.flush()
    await audit.record(db, actor, "playbook.run.requested", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=_label(alarm),
                       changes={"outbox_id": str(item.id), "integration": inst.name, "product": c.manifest.label,
                                "playbook": name, "playbook_id": playbook_id},
                       log_fields={"outbox_id": str(item.id), "integration_id": str(inst.id)})
    return item


async def runs(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> list[dict[str, Any]]:
    alarm = await get_alarm(db, actor, alarm_id)
    items = (await db.scalars(select(OutboxItem).where(OutboxItem.alarm_id == alarm.id, OutboxItem.kind == "playbook_run")
                              .order_by(OutboxItem.created_at.desc()).limit(50))).all()
    return [view(i) for i in items]


def view(item: OutboxItem) -> dict[str, Any]:
    p = item.payload or {}
    result = p.get("result") or {}
    return {"id": str(item.id), "status": item.status, "playbook": p.get("playbook_name"), "product": p.get("product"),
            "integration": p.get("integration"), "requested_by": item.created_label, "created_at": item.created_at,
            "sent_at": item.sent_at, "attempts": item.attempts, "last_error_code": item.last_error_code,
            "last_error": item.last_error if item.status == "dead" else None, "run_id": result.get("id"),
            "run_url": result.get("url"), "run_state": result.get("state"), "version": item.version}


async def deliver(db: AsyncSession, item: OutboxItem, alarm: Alarm | None) -> str:
    """Starts the playbook (the item is already claimed). Returns 'sent' or 'dead'."""
    from app.core.db import session_scope

    bind_context(tenant_id=item.tenant_id, alarm_id=item.alarm_id)
    inst = await db.get(Integration, item.integration_id)
    # Only a plugin type the Super Admin still allows (items queued before it was turned off are not sent).
    connector = await instances.usable_connector(db, inst.plugin) if inst is not None else None
    result, error = None, None
    if alarm is None or inst is None or connector is None or not inst.enabled:
        error = "The alarm, the SOAR integration or its type no longer exists or is turned off."
    elif not await enabled(db, alarm.tenant_id, alarm.organization_id):
        error = "Starting playbooks was turned off for this organization before the playbook started."
    else:
        try:
            p = item.payload or {}
            result = await instances.act(db, inst, connector, p.get("action") or ACTION, dict(p.get("args") or {}),
                                         dict(p.get("context") or {}))
        except instances.IntegrationFailed as e:
            error = e.public
        except Exception as exc:  # noqa: BLE001 - never left sending: a failure goes to the dead letter
            emit_error("playbook.run.failed", exc, outbox_id=str(item.id))
            error = "Internal error while starting the playbook."
    async with session_scope("tenant", item.tenant_id) as tdb:
        p = dict(item.payload or {})
        name, product = p.get("playbook_name") or "", p.get("product") or ""
        if error is None and result is not None:
            p["result"] = {"id": result.id, "url": result.url, "state": result.fields.get("State") or result.title}
            res = await tdb.execute(update(OutboxItem).where(OutboxItem.id == item.id, *_claimed(item, item.claimed_at))
                                    .values(status="sent", sent_at=datetime.now(UTC), payload=p, last_error_code=None,
                                            last_error=None, version=OutboxItem.version + 1))
            if res.rowcount != 1:
                return "skipped"  # ended meanwhile (unknown outcome): the analyst decides
            tdb.add(JournalEntry(tenant_id=item.tenant_id, alarm_id=item.alarm_id, author_label="Nexum", type="sync",
                                 body=f"Playbook {name} started on {product}" + (f": run {result.id}." if result.id else "."),
                                 details={"event": "playbook_started", "outbox_id": str(item.id), "playbook": name,
                                          "product": product, "run_id": result.id, "run_url": result.url}))
            await audit.record(tdb, system_actor(), "playbook.run.started", tenant_id=item.tenant_id, target_type="alarm",
                               target_id=item.alarm_id, target_label=_label(alarm),
                               changes={"outbox_id": str(item.id), "playbook": name, "product": product, "run_id": result.id},
                               log_fields={"outbox_id": str(item.id)})
            await platform_events.resolve(tdb, f"integration:{item.integration_id}", "playbook.run.failed")
            status = "sent"
        else:
            await fail(tdb, item, alarm, error or "", claimed_at=item.claimed_at)
            status = "dead"
        await tdb.commit()
    return status


def _claimed(item: OutboxItem, claimed_at: datetime | None) -> list[Any]:
    """The item is still this worker's: sending, under the claim it took."""
    return [OutboxItem.status == "sending", OutboxItem.claimed_at == claimed_at]


async def fail(tdb: AsyncSession, item: OutboxItem, alarm: Alarm | None, error: str, *,
               claimed_at: datetime | None, code: str = "playbook_failed") -> None:
    """The playbook run goes to the dead letter, with its journal entry, audit record and platform event, in the
    caller's transaction. `unknown_outcome`: the worker stopped while starting it (it may have started: the
    analyst checks the SOAR before starting it again)."""
    name, product = (item.payload or {}).get("playbook_name") or "", (item.payload or {}).get("product") or ""
    res = await tdb.execute(update(OutboxItem).where(OutboxItem.id == item.id, *_claimed(item, claimed_at)).values(
        status="dead", last_error_code=code, last_error=(error or "")[:500], failed_at=func.now(),
        version=OutboxItem.version + 1))
    if res.rowcount != 1:
        return  # another worker has the item since: its result stands
    if alarm is not None:
        tdb.add(JournalEntry(tenant_id=item.tenant_id, alarm_id=item.alarm_id, author_label="Nexum", type="sync",
                             body=f"Playbook {name} not started on {product}: {error}",
                             details={"event": "playbook_failed", "outbox_id": str(item.id), "playbook": name,
                                      "product": product}))
        await audit.record(tdb, system_actor(), "playbook.run.failed", tenant_id=item.tenant_id,
                           target_type="alarm", target_id=item.alarm_id, target_label=_label(alarm),
                           outcome="failed", changes={"outbox_id": str(item.id), "playbook": name,
                                                      "product": product, "error": (error or "")[:300]},
                           log_fields={"outbox_id": str(item.id)})
        await platform_events.open_problem(
            tdb, f"integration:{item.integration_id}", "playbook.run.failed",
            f"Playbooks on {product} are not being started", tenant_id=item.tenant_id,
            details={"integration_id": str(item.integration_id)})
    else:
        emit("playbook.run.failed", outbox_id=str(item.id))


async def get_run(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, item_id: uuid.UUID) -> OutboxItem:
    alarm = await get_alarm(db, actor, alarm_id)
    item = await db.scalar(select(OutboxItem).where(OutboxItem.id == item_id, OutboxItem.alarm_id == alarm.id,
                                                    OutboxItem.kind == "playbook_run"))
    if item is None:
        raise NotFound("playbook_run_not_found", "Playbook run not found.")
    return item


__all__ = ["available", "request", "runs", "deliver", "view"]
