"""Updates to the sources through the transactional outbox (docs/RELIABILITY.md, *Outbound sync*).

`add` writes an update in the caller's transaction (the approval that causes it). The scheduler's `relay` queues
the due items on the worker stream (Redis down: they wait in the table); a worker `deliver`s one item at a time
(claimed with a conditional update, so a duplicate job is harmless). A transient failure is retried with
exponential backoff and jitter; a permanent failure, or the last attempt, ends in the dead letter: a journal entry
on the alarm, a platform event, and *Send again* for the analyst. Updates of one alarm are sent in order; so are its
playbooks, apart from them.
"""

import asyncio
import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from redis.exceptions import RedisError
from sqlalchemy import and_, delete, exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.connectors.factory import build_connector
from app.connectors.http import ConnectorError, SourceHttp, new_client
from app.core.errors import Conflict, NotFound
from app.core.logging import bind_context, emit, emit_error
from app.core.redis import get_redis
from app.domain.alarm_states import OPEN_STATES
from app.ingestion import queue
from app.models import Alarm, Connector, JournalEntry, OutboxItem
from app.services import audit, history, platform_events, working
from app.services.alarm_queries import get_alarm
from app.services.context import Actor, system_actor

MAX_ATTEMPTS = 10
FIRST_BACKOFF = 30.0
MAX_BACKOFF = 3600.0
# A worker died while sending. Longer than the slowest delivery (each source call retries up to four times with
# Retry-After waits of up to 5 min), so a live worker never loses its item to another.
STALE_SENDING = timedelta(minutes=90)
STALE_PLAYBOOK = timedelta(minutes=5)  # a start waits for a free place 10 s and for the SOAR a minute
RELAY_BATCH = 200
QUEUED_TTL = 120
PERMANENT = {"permission_denied", "not_found", "invalid_response", "not_supported", "configuration", "internal",
             "unknown_outcome", working.SOURCE_OFF}


def now() -> datetime:
    return datetime.now(UTC)


def queued_key(item_id: uuid.UUID | str) -> str:
    return f"outbox:queued:{item_id}"


def backoff(attempt: int) -> timedelta:
    """30 s, 60 s, 2 min … capped at 1 h, with ±20 % jitter."""
    base = min(FIRST_BACKOFF * 2 ** max(attempt - 1, 0), MAX_BACKOFF)
    return timedelta(seconds=base * random.uniform(0.8, 1.2))  # noqa: S311 - jitter, not security


def _label(alarm: Alarm) -> str:
    return ((alarm.external_ref or "") + " " + alarm.title[:200]).strip()


async def add(db: AsyncSession, alarm: Alarm, *, comment: str | None, created_label: str, labels: tuple[str, ...] = (),
              run_id: uuid.UUID | None = None, close: str | None = None, outcome: str | None = None) -> OutboxItem:
    """An update of the alarm's source incident, in the caller's transaction. `close`: the reason the incident is
    closed, for sources that accept it; `outcome`: as what (none: a duplicate)."""
    payload: dict = {"comment": comment or None, "labels": list(labels)}
    if close:
        payload |= {"close": close[:1000], **({"outcome": outcome} if outcome else {})}
    item = OutboxItem(tenant_id=alarm.tenant_id, alarm_id=alarm.id, connector_id=alarm.connector_id, run_id=run_id,
                      kind="source_update", payload=payload,
                      status="pending", next_attempt_at=now(), created_label=created_label)
    db.add(item)
    await db.flush()
    emit("source.update.queued", outbox_id=str(item.id), alarm_id=str(alarm.id), labels=len(labels),
         comment=bool(comment))
    return item


async def withdraw_closure(db: AsyncSession, actor: Actor, alarm: Alarm) -> None:
    """The alarm is open again: the closures of its incident not sent yet are withdrawn, in the caller's transaction. A
    comment that goes with one stays; an update with nothing left is removed. One a worker has already taken is looked at
    again by `deliver`."""
    found = (await db.scalars(select(OutboxItem).where(
        OutboxItem.alarm_id == alarm.id, OutboxItem.kind == "source_update", OutboxItem.status.in_(("pending", "dead")),
        OutboxItem.payload.has_key("close")).with_for_update())).all()
    for item in found:
        left = {k: v for k, v in item.payload.items() if k not in ("close", "outcome")}
        if left.get("comment") or left.get("labels"):
            await db.execute(update(OutboxItem).where(OutboxItem.id == item.id).values(
                payload=left, version=OutboxItem.version + 1))
        else:
            await db.execute(delete(OutboxItem).where(OutboxItem.id == item.id))
    if found:
        history.record(db, alarm.tenant_id, alarm.id, "source_closure_withdrawn", actor=actor)


async def relay() -> dict[str, int]:
    """Queue the due items on the worker stream, oldest first, one per alarm and kind at a time."""
    from app.core.db import session_scope
    stale = await _recover_stale()
    async with session_scope("platform") as db:
        earlier = aliased(OutboxItem)
        due = list((await db.scalars(
            select(OutboxItem.id).where(
                OutboxItem.status == "pending", OutboxItem.next_attempt_at <= now(),
                ~exists().where(and_(earlier.alarm_id == OutboxItem.alarm_id, earlier.created_at < OutboxItem.created_at,
                                     earlier.kind == OutboxItem.kind,  # a playbook never waits behind the source
                                     earlier.status.in_(("pending", "sending")))))
            .order_by(OutboxItem.created_at).limit(RELAY_BATCH))).all())
    queued = 0
    try:
        r = get_redis()
        for item_id in due:
            if await r.set(queued_key(item_id), "1", nx=True, ex=QUEUED_TTL):
                await queue.enqueue_sync(r, item_id)
                queued += 1
    except RedisError as exc:  # the items stay pending in the table and are queued on a later tick
        emit_error("system.dependency.unavailable", exc, dependency="redis")
    return {"due": len(due), "queued": queued, "stale": stale}


async def _recover_stale() -> int:
    """Items left sending by a worker that died. A source update is sent again (the marker in the comment keeps
    it from being written twice) until its attempts run out; a playbook is never started again on its own (it may
    have started): it goes to the dead letter as unknown_outcome, for the analyst to check the SOAR."""
    from app.core.db import session_scope
    from app.soar import playbooks
    async with session_scope("platform") as db:
        items = list((await db.scalars(select(OutboxItem).where(
            OutboxItem.status == "sending",
            or_(OutboxItem.claimed_at < now() - STALE_SENDING,
                and_(OutboxItem.kind == "playbook_run", OutboxItem.claimed_at < now() - STALE_PLAYBOOK))))).all())
    for item in items:
        async with session_scope("tenant", item.tenant_id) as db:
            alarm = await db.get(Alarm, item.alarm_id)
            if item.kind == "playbook_run":
                await playbooks.fail(db, item, alarm, "The worker stopped while starting the playbook: check the "
                                     "SOAR before starting it again.", claimed_at=item.claimed_at,
                                     code="unknown_outcome")
            elif item.attempts >= MAX_ATTEMPTS:
                await _dead(db, item, alarm, await db.get(Connector, item.connector_id),
                            ConnectorError("unknown_outcome", "The worker stopped while sending, attempts exhausted."))
            else:
                await db.execute(update(OutboxItem).where(OutboxItem.id == item.id, OutboxItem.status == "sending",
                                                          OutboxItem.claimed_at == item.claimed_at)
                                 .values(status="pending", next_attempt_at=now(), version=OutboxItem.version + 1))
            await db.commit()
    return len(items)


async def deliver(item_id: uuid.UUID, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """Send one item. Returns its status afterwards ('skipped' when another worker has it or it is not due)."""
    from app.core.db import session_scope
    async with session_scope("platform") as db:
        item = (await db.scalars(update(OutboxItem).where(
            OutboxItem.id == item_id, OutboxItem.status == "pending", OutboxItem.next_attempt_at <= now())
            .values(status="sending", claimed_at=now(), attempts=OutboxItem.attempts + 1,
                    version=OutboxItem.version + 1).returning(OutboxItem))).one_or_none()
        await db.commit()
        if item is None:
            return "skipped"
        alarm = await db.get(Alarm, item.alarm_id)
        if item.kind == "playbook_run":
            return await _deliver_playbook(db, item, alarm)
        connector = await db.get(Connector, item.connector_id)
    bind_context(tenant_id=item.tenant_id, alarm_id=item.alarm_id, connector_id=item.connector_id)
    error: ConnectorError | None = None
    client = new_client(transport)
    try:
        if alarm is None or connector is None:
            raise ConnectorError("not_found", "The alarm or its source no longer exists.")
        if not connector.enabled:  # not kept for later: an old closure would reach the source when it is on again
            raise ConnectorError(working.SOURCE_OFF, working.SOURCE_OFF_TEXT)
        plugin, source = build_connector(connector, SourceHttp(client=client))
        labels = item.payload.get("labels") or [] if plugin.capabilities.push_labels else []
        comment = item.payload.get("comment") if plugin.capabilities.push_comment else None
        # Reopened since: its incident is not closed behind the analyst's back.
        close = item.payload.get("close") if plugin.capabilities.push_close and alarm.state not in OPEN_STATES else None
        parts = [*(["comment"] if comment else []), *(["labels"] if labels else []), *(["closed"] if close else [])]
        if not parts and item.payload.get("close") and plugin.capabilities.push_close:
            return await _nothing_left(item)
        if not parts:
            raise ConnectorError("not_supported", "This source does not accept these updates.")
        if close:
            await source.update_incident(alarm.external_id, comment=comment, comment_id=str(item.id), labels=labels,
                                         close=close, outcome=item.payload.get("outcome"))
        else:
            await source.update_incident(alarm.external_id, comment=comment, comment_id=str(item.id), labels=labels)
    except asyncio.CancelledError:  # the worker stops: sent again by another one (its reference avoids a second comment)
        await _give_back(item)
        raise
    except ConnectorError as exc:
        error = exc
    except Exception as exc:  # noqa: BLE001 - never left sending: an unexpected failure is a permanent one
        emit_error("source.update.failed", exc, outbox_id=str(item.id))
        error = ConnectorError("internal", "Internal error while sending the update.")
    finally:
        await client.aclose()

    async with session_scope("tenant", item.tenant_id) as db:
        if error is None:
            await _sent(db, item, alarm, connector, parts, labels)
            status = "sent"
        elif error.code not in PERMANENT and item.attempts < MAX_ATTEMPTS:
            await db.execute(update(OutboxItem).where(OutboxItem.id == item.id, *_mine(item)).values(
                status="pending", next_attempt_at=now() + backoff(item.attempts), last_error_code=error.code,
                last_error=str(error)[:500], version=OutboxItem.version + 1))
            emit("source.update.retry", outbox_id=str(item.id), error_code=error.code, attempts=item.attempts,
                 http_status=error.http_status)
            status = "pending"
        else:
            await _dead(db, item, alarm, connector, error)
            status = "dead"
        await db.commit()
    return status


def _mine(item: OutboxItem) -> list:
    """The item is still under this worker's claim (a stale reclaim gives it to another worker)."""
    return [OutboxItem.status == "sending", OutboxItem.claimed_at == item.claimed_at]


async def _nothing_left(item: OutboxItem) -> str:
    """Only a closure, and the alarm was reopened after the worker took it: withdrawn, as `withdraw_closure` does."""
    from app.core.db import session_scope
    async with session_scope("tenant", item.tenant_id) as db:
        res = await db.execute(delete(OutboxItem).where(OutboxItem.id == item.id, *_mine(item)))
        if res.rowcount == 1:
            history.record(db, item.tenant_id, item.alarm_id, "source_closure_withdrawn")
        await db.commit()
    return "withdrawn"


async def _give_back(item: OutboxItem) -> None:
    from app.core.db import session_scope
    async with session_scope("tenant", item.tenant_id) as db:
        await db.execute(update(OutboxItem).where(OutboxItem.id == item.id, *_mine(item)).values(
            status="pending", next_attempt_at=now(), version=OutboxItem.version + 1))
        await db.commit()


async def _sent(db: AsyncSession, item: OutboxItem, alarm: Alarm, connector: Connector, parts: list[str],
                labels: list[str]) -> None:
    """`parts`, `labels`: what was written, less than asked where the source does not take all of it."""
    res = await db.execute(update(OutboxItem).where(OutboxItem.id == item.id, *_mine(item)).values(
        status="sent", sent_at=now(), last_error_code=None, last_error=None, version=OutboxItem.version + 1))
    if res.rowcount != 1:
        return
    db.add(JournalEntry(tenant_id=item.tenant_id, alarm_id=item.alarm_id, author_label="Nexum", type="sync",
                        body=f"Update sent to {connector.name}: {', '.join(parts)}.",
                        details={"event": "source_update_sent", "outbox_id": str(item.id), "parts": parts,
                                 "connector": connector.name, "labels": labels}))
    await audit.record(db, system_actor(), "source.update.sent", tenant_id=item.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=_label(alarm),
                       changes={"outbox_id": str(item.id), "connector": connector.name, "parts": parts,
                                "attempts": item.attempts},
                       log_fields={"outbox_id": str(item.id), "attempts": item.attempts})
    await platform_events.resolve(db, f"connector:{connector.id}", "source.update.failed")


async def _dead(db: AsyncSession, item: OutboxItem, alarm: Alarm | None, connector: Connector | None,
                error: ConnectorError) -> None:
    res = await db.execute(update(OutboxItem).where(OutboxItem.id == item.id, *_mine(item)).values(
        status="dead", last_error_code=error.code, last_error=str(error)[:500], failed_at=now(),
        version=OutboxItem.version + 1))
    if res.rowcount != 1:
        return
    if alarm is None or connector is None:
        emit("source.update.failed", outbox_id=str(item.id), error_code=error.code, attempts=item.attempts)
        return
    db.add(JournalEntry(tenant_id=item.tenant_id, alarm_id=item.alarm_id, author_label="Nexum", type="sync",
                        body=f"Update not sent to {connector.name}: {error.code}.",
                        details={"event": "source_update_failed", "outbox_id": str(item.id),
                                 "connector": connector.name, "error_code": error.code}))
    await audit.record(db, system_actor(), "source.update.failed", tenant_id=item.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=_label(alarm),
                       changes={"outbox_id": str(item.id), "connector": connector.name, "error_code": error.code,
                                "attempts": item.attempts},
                       log_fields={"outbox_id": str(item.id), "error_code": error.code, "attempts": item.attempts,
                                   "http_status": error.http_status})
    if error.code == working.SOURCE_OFF:
        return  # an administrator's choice, not a problem of the source
    await platform_events.open_problem(
        db, f"connector:{connector.id}", "source.update.failed",
        f"Updates to {connector.name} are not being sent: {error.code}", tenant_id=item.tenant_id,
        details={"error_code": error.code, "connector_id": str(connector.id)})


async def _deliver_playbook(db: AsyncSession, item: OutboxItem, alarm: Alarm | None) -> str:
    """Start an approved playbook. Once: a failure goes to the dead letter, never retried on its own (the request
    may have reached the SOAR, and a playbook started twice runs its actions twice). The analyst decides."""
    from app.soar import playbooks
    return await playbooks.deliver(db, item, alarm)


async def resend(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, item_id: uuid.UUID, version: int,
                 kind: str) -> OutboxItem:
    """Send a dead item again (after the cause is fixed: permissions, connector settings). `kind`: the route's own
    kind of item (each route checks the permission for its kind: a source update never restarts a playbook)."""
    alarm = await get_alarm(db, actor, alarm_id)
    item = await db.scalar(select(OutboxItem).where(OutboxItem.id == item_id, OutboxItem.alarm_id == alarm.id,
                                                    OutboxItem.kind == kind))
    if item is None:
        raise NotFound("outbox_item_not_found", "Update not found.")
    if item.kind == "playbook_run":
        from app.soar import playbooks
        await playbooks.refuse_second(db, alarm, item.integration_id, (item.payload or {}).get("args") or {})
    res = await db.execute(update(OutboxItem).where(
        OutboxItem.id == item.id, OutboxItem.status == "dead", OutboxItem.version == version)
        .values(status="pending", attempts=0, next_attempt_at=now(), version=OutboxItem.version + 1))
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This update was changed meanwhile. Reload and try again.")
    event = "playbook.run.resent" if item.kind == "playbook_run" else "source.update.resent"
    await audit.record(db, actor, event, tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=_label(alarm),
                       changes={"outbox_id": str(item.id), "previous_error": item.last_error_code})
    history.record(db, alarm.tenant_id, alarm.id, "sync_resent", actor=actor, outbox_id=str(item.id), kind=item.kind)
    await db.refresh(item)
    return item


async def updated(db: AsyncSession, alarm_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Those whose source incident already had an update, or has one on its way; one that failed is neither."""
    if not alarm_ids:
        return set()
    return set((await db.scalars(select(OutboxItem.alarm_id).where(OutboxItem.alarm_id.in_(alarm_ids),
                                                                   OutboxItem.kind == "source_update",
                                                                   OutboxItem.status != "dead"))).all())


async def for_runs(db: AsyncSession, run_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[tuple[OutboxItem, str | None]]]:
    """The updates of the source of each investigation run, with the number of their alarm: the approval of a case sends one
    to each alarm it confirms. The latest of each alarm, in the order they were made."""
    found: dict[uuid.UUID, dict[uuid.UUID, tuple[OutboxItem, str | None]]] = {}
    if run_ids:
        rows = await db.execute(select(OutboxItem, Alarm.external_ref).join(Alarm, Alarm.id == OutboxItem.alarm_id)
                                .where(OutboxItem.run_id.in_(run_ids), OutboxItem.kind == "source_update")
                                .order_by(OutboxItem.created_at))
        for item, ref in rows:
            found.setdefault(item.run_id, {})[item.alarm_id] = (item, ref)  # type: ignore[arg-type]
    return {run_id: list(by_alarm.values()) for run_id, by_alarm in found.items()}


def view(item: OutboxItem, ref: str | None) -> dict[str, Any]:
    return {"id": str(item.id), "alarm_id": str(item.alarm_id), "ref": ref, "status": item.status,
            "attempts": item.attempts, "sent_at": item.sent_at,
            "next_attempt_at": item.next_attempt_at, "last_error_code": item.last_error_code,
            "created_label": item.created_label, "version": item.version}
