"""Alarm queue, detail and handling."""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.ai import runs as inv_runs
from app.api.deps import Signed, require, tenant_of
from app.api.schemas import (
    AlarmListItem,
    AlarmOut,
    AlarmPage,
    AlarmRef,
    AlarmState,
    AssigneeOut,
    AssignIn,
    BulkAction,
    BulkActOut,
    CaseRef,
    CloseIn,
    ConnectorRef,
    EntityOut,
    InvestigationSummary,
    JournalIn,
    JournalOut,
    NotAnalysedOut,
    OccurrenceOut,
    OrganizationRef,
    Ref,
    RelatedAlarmOut,
    RelatedOut,
    ReopenIn,
    StateIn,
    VersionIn,
)
from app.cases import coverage
from app.cases.membership import case_label
from app.core.errors import Forbidden, Invalid
from app.core.permissions import Perm
from app.investigation import service as investigations
from app.models import Alarm, AlarmEntity, Case, Connector, Organization, User
from app.services import alarms, idempotency, list_order
from app.services.alarm_queries import (
    RELATED_DAYS,
    Filters,
    View,
    get_alarm,
    list_alarms,
    occurrence_counts,
    occurrences,
    related,
    scoped,
    severity_counts,
    stalled_cutoff_for,
    trend,
    view_counts,
)

router = APIRouter(prefix="/api/v1/alarms", tags=["alarms"])

READ = require(Perm.ALARM_READ)
HANDLE = require(Perm.ALARM_HANDLE)


def _stalled_hours(a: Alarm, cutoff) -> int | None:
    """Hours the owner has left an in-charge alarm untouched, only when past the tenant's threshold."""
    if cutoff is None or a.state != "acknowledged" or a.owner_id is None:
        return None
    last = a.owner_active_at or a.acknowledged_at
    if last is None or last >= cutoff:
        return None
    from datetime import UTC, datetime
    return int((datetime.now(UTC) - last).total_seconds() // 3600)


async def case_refs(s: Signed, alarms: list[Alarm]) -> dict[uuid.UUID, CaseRef]:
    ids = {a.case_id for a in alarms if a.case_id}
    if not ids:
        return {}
    rows = (await s.db.execute(select(Case.id, Case.number).where(Case.id.in_(ids)))).all()
    return {r.id: CaseRef(id=r.id, ref=f"CASE-{r.number}") for r in rows}


async def duplicate_refs(s: Signed, alarms: list[Alarm]) -> dict[uuid.UUID, AlarmRef]:
    """The alarms the given ones repeat (open duplicates and closed ones alike)."""
    ids = {a.duplicate_of for a in alarms if a.duplicate_of}
    if not ids:
        return {}
    rows = (await s.db.execute(scoped(s.actor, select(Alarm.id, Alarm.external_ref).where(Alarm.id.in_(ids))))).all()
    return {r.id: AlarmRef(id=r.id, ref=r.external_ref) for r in rows}


def item(a: Alarm, organization_name: str, organization_code: str, connector_name: str, owner_name: str | None) -> AlarmListItem:
    return AlarmListItem(
        id=a.id, severity=a.severity, title=a.title, state=a.state, outcome=a.outcome,
        organization=OrganizationRef(id=a.organization_id, name=organization_name, code=organization_code),
        connector=ConnectorRef(id=a.connector_id, name=connector_name, type=a.source_type),
        external_ref=a.external_ref, owner=Ref(id=a.owner_id, name=owner_name) if a.owner_id and owner_name else None,
        created_at=a.created_at, source_created_at=a.source_created_at, version=a.version,
    )


async def detail(s: Signed, a: Alarm) -> AlarmOut:
    organization = await s.db.get(Organization, a.organization_id)
    connector = await s.db.get(Connector, a.connector_id)
    owner = await s.db.scalar(select(User.display_name).where(User.id == a.owner_id)) if a.owner_id else None
    entities = (await s.db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id == a.id)
                                   .order_by(AlarmEntity.type, AlarmEntity.value))).all()
    base = item(a, organization.name, organization.code, connector.name, owner)
    base.case = (await case_refs(s, [a])).get(a.case_id) if a.case_id else None
    base.duplicate = (await duplicate_refs(s, [a])).get(a.duplicate_of) if a.duplicate_of else None
    if a.follows_case_id and not a.case_id and (followed := await s.db.get(Case, a.follows_case_id)):
        base.follows = CaseRef(id=followed.id, ref=case_label(followed))
    base.case_role = a.case_role
    series = await occurrences(s.db, a)
    base.occurrences = len(series)
    base.last_occurrence_at = series[-1].created_at if series else None
    if s.actor.can(Perm.AI_USE):
        found = (await investigations.summaries(s.db, [a.id])).get(a.id)
        base.investigation = InvestigationSummary(**found) if found else None
    return AlarmOut(
        **base.model_dump(), description=a.description, source_type=a.source_type, source_severity=a.source_severity,
        source_status=a.source_status, rule_name=a.rule_name, external_url=a.external_url,
        mitre_tactics=a.mitre_tactics, mitre_techniques=a.mitre_techniques, products=a.products,
        duplicate_of=a.duplicate_of, acknowledged_at=a.acknowledged_at, closed_at=a.closed_at,
        first_event_at=a.first_event_at, last_event_at=a.last_event_at, source_updated_at=a.source_updated_at,
        entities=[EntityOut(type=e.type, value=e.value, details=e.details) for e in entities],
        series=[OccurrenceOut(id=o.id, ref=o.external_ref, external_url=o.external_url, state=o.state,
                              created_at=o.created_at) for o in series],
    )


def queue_filters(
    view: View = "open",
    severity: list[Literal["critical", "high", "medium", "low"]] | None = Query(None),
    state: list[AlarmState] | None = Query(None),
    organization_id: list[uuid.UUID] | None = Query(None),
    connector_id: list[uuid.UUID] | None = Query(None),
    owner_id: uuid.UUID | None = None,
    q: str | None = Query(None, max_length=200),
    related_to: uuid.UUID | None = None,
    since: datetime | None = Query(None, alias="from"),
    until: datetime | None = Query(None, alias="to"),
) -> Filters:
    for v in (since, until):
        if v is not None and v.tzinfo is None:
            raise Invalid("invalid_time_range", "Times need a time zone (ISO 8601 with offset or Z).")
    if since and until and since >= until:
        raise Invalid("invalid_time_range", "The end of the time range is before its start.")
    return Filters(view=view, severity=severity, state=state, organization_id=organization_id, connector_id=connector_id,
                   owner_id=owner_id, q=q or None, related_to=related_to, since=since, until=until)


@router.get("", response_model=AlarmPage)
async def queue(
    f: Filters = Depends(queue_filters),
    sort: str = Query(list_order.DEFAULT, max_length=20),
    cursor: str | None = Query(None, max_length=2000),
    limit: int = Query(50, ge=1, le=200),
    s: Signed = Depends(READ),
) -> AlarmPage:
    tenant_of(s)
    if f.related_to:
        await get_alarm(s.db, s.actor, f.related_to)  # the alarm the filter refers to must be visible
    sort = list_order.allowed(sort, ai=s.actor.can(Perm.AI_USE))
    rows, next_cursor, total = await list_alarms(s.db, s.actor, f, sort, cursor, limit)
    found = await investigations.summaries(s.db, [r.alarm.id for r in rows]) if s.actor.can(Perm.AI_USE) else {}
    cases = await case_refs(s, [r.alarm for r in rows])
    dups = await duplicate_refs(s, [r.alarm for r in rows])
    occ = await occurrence_counts(s.db, [r.alarm.id for r in rows])
    cutoff = await stalled_cutoff_for(s.db, s.actor)
    return AlarmPage(items=[item(r.alarm, r.organization_name, r.organization_code, r.connector_name, r.owner_name)
                            .model_copy(update={"investigation": InvestigationSummary(**found[r.alarm.id]) if r.alarm.id in found
                                                 else None, "case": cases.get(r.alarm.case_id),
                                                "duplicate": dups.get(r.alarm.duplicate_of),
                                                "occurrences": occ.get(r.alarm.id, (0, None))[0],
                                                "last_occurrence_at": occ.get(r.alarm.id, (0, None))[1],
                                                "stalled_hours": _stalled_hours(r.alarm, cutoff)}) for r in rows],
                     next_cursor=next_cursor, total=total)


@router.get("/counts", response_model=dict[str, int])
async def counts(f: Filters = Depends(queue_filters), s: Signed = Depends(READ)) -> dict[str, int]:
    """The alarms of every view, for the view menu: every filter but the view."""
    tenant_of(s)
    if f.related_to:
        await get_alarm(s.db, s.actor, f.related_to)
    return await view_counts(s.db, s.actor, f)


@router.get("/trend")
async def queue_trend(organization_id: list[uuid.UUID] | None = Query(None), s: Signed = Depends(READ)) -> dict:
    """Received per hour (24 h), received and closed in 24 h, open per severity: the widgets above the queue."""
    tenant_of(s)
    return await trend(s.db, s.actor, organization_id)


@router.get("/severity-counts", response_model=dict[str, int])
async def severity_count(f: Filters = Depends(queue_filters), s: Signed = Depends(READ)) -> dict[str, int]:
    """Per severity, with the queue's other filters applied: the counts shown in the severity menu."""
    tenant_of(s)
    if f.related_to:
        await get_alarm(s.db, s.actor, f.related_to)
    return await severity_counts(s.db, s.actor, f)


# Before /{alarm_id}: declared after it, the path would be read as an alarm's id.
@router.get("/assignable", response_model=list[AssigneeOut])
async def assignable(organization_id: uuid.UUID, s: Signed = Depends(require(Perm.ALARM_ASSIGN_ANY))) -> list[AssigneeOut]:
    """Active users who can handle alarms of one organization: for assigning a queue selection to someone."""
    return [AssigneeOut(id=u.id, display_name=u.display_name, role=u.role)
            for u in await alarms.org_handlers(s.db, s.actor, organization_id)]


@router.get("/{alarm_id}", response_model=AlarmOut)
async def get_one(alarm_id: uuid.UUID, s: Signed = Depends(READ)) -> AlarmOut:
    return await detail(s, await get_alarm(s.db, s.actor, alarm_id))


@router.get("/{alarm_id}/related", response_model=RelatedOut)
async def related_alarms(alarm_id: uuid.UUID, limit: int = Query(5, ge=1, le=50), s: Signed = Depends(READ)) -> RelatedOut:
    """Alarms of the same organization sharing an entity with this one in the last 30 days: open ones first."""
    rows, total = await related(s.db, s.actor, alarm_id, limit)
    return RelatedOut(total=total, days=RELATED_DAYS, items=[
        RelatedAlarmOut(id=a.id, external_ref=a.external_ref, title=a.title, severity=a.severity, state=a.state,
                        outcome=a.outcome, created_at=a.created_at, shared=shared) for a, shared in rows])


@router.get("/{alarm_id}/raw")
async def raw(alarm_id: uuid.UUID, s: Signed = Depends(READ)) -> dict:
    a = await get_alarm(s.db, s.actor, alarm_id)
    return await s.db.scalar(select(Alarm.raw).where(Alarm.id == a.id)) or {}


async def _done(s: Signed, a: Alarm) -> AlarmOut:
    await s.db.commit()
    return await detail(s, await get_alarm(s.db, s.actor, a.id))


class BulkActionIn(BulkAction):
    alarm_ids: list[uuid.UUID] = Field(min_length=1, max_length=alarms.MAX_BULK)


class AlarmIdsIn(BaseModel):
    alarm_ids: list[uuid.UUID] = Field(min_length=1, max_length=alarms.MAX_BULK)


@router.post("/not-analysed", response_model=NotAnalysedOut)
async def not_analysed(body: AlarmIdsIn, s: Signed = Depends(HANDLE)) -> NotAnalysedOut:
    """Before closing these alarms: the open ones that no investigation has been about."""
    if not s.actor.can(Perm.AI_USE):
        return NotAnalysedOut(refs=[])
    found = [await get_alarm(s.db, s.actor, i) for i in dict.fromkeys(body.alarm_ids)]
    return NotAnalysedOut.of(await coverage.not_analysed(s.db, found))


@router.post("/bulk", response_model=BulkActOut)
async def bulk(body: BulkActionIn, s: Signed = Depends(HANDLE)) -> BulkActOut:
    """Act on a queue selection at once (up to 100): run the investigation, assign, or close. An alarm that cannot
    be acted on is skipped with its reason; the rest go ahead."""
    if body.action == "investigate":
        if not s.actor.can(Perm.AI_USE):
            raise Forbidden("forbidden", "You cannot start investigations.")
        started, skipped = await investigations.start_many(s.db, s.actor, body.alarm_ids)
        await s.db.commit()
        for run in started:
            await inv_runs.enqueue(run.id)
        return BulkActOut(done=len(started), skipped=skipped)
    done, skipped = await alarms.bulk_act(s.db, s.actor, body.action, body.alarm_ids,
                                          user_id=body.user_id, outcome=body.outcome, note=body.note)
    await s.db.commit()
    return BulkActOut(done=done, skipped=skipped)


@router.post("/{alarm_id}/take", response_model=AlarmOut)
async def take(alarm_id: uuid.UUID, s: Signed = Depends(HANDLE)) -> AlarmOut:
    return await _done(s, await alarms.take(s.db, s.actor, alarm_id))


@router.post("/{alarm_id}/separate", response_model=AlarmOut)
async def separate(alarm_id: uuid.UUID, body: VersionIn, s: Signed = Depends(HANDLE)) -> AlarmOut:
    """*Not part of the series*: the occurrence becomes an alarm of its own."""
    return await _done(s, await alarms.separate(s.db, s.actor, alarm_id, body.version))


@router.post("/{alarm_id}/release", response_model=AlarmOut)
async def release(alarm_id: uuid.UUID, body: VersionIn, s: Signed = Depends(HANDLE)) -> AlarmOut:
    return await _done(s, await alarms.release(s.db, s.actor, alarm_id, body.version))


@router.post("/{alarm_id}/assign", response_model=AlarmOut)
async def assign(alarm_id: uuid.UUID, body: AssignIn, s: Signed = Depends(require(Perm.ALARM_ASSIGN_ANY))) -> AlarmOut:
    return await _done(s, await alarms.assign(s.db, s.actor, alarm_id, body.user_id, body.version))


@router.get("/{alarm_id}/assignees", response_model=list[AssigneeOut])
async def assignees(alarm_id: uuid.UUID, s: Signed = Depends(require(Perm.ALARM_ASSIGN_ANY))) -> list[AssigneeOut]:
    return [AssigneeOut(id=u.id, display_name=u.display_name, role=u.role)
            for u in await alarms.assignable_users(s.db, s.actor, alarm_id)]


@router.post("/{alarm_id}/state", response_model=AlarmOut)
async def change_state(alarm_id: uuid.UUID, body: StateIn, s: Signed = Depends(HANDLE)) -> AlarmOut:
    return await _done(s, await alarms.change_state(s.db, s.actor, alarm_id, body.state, body.version, body.note))


@router.post("/{alarm_id}/close", response_model=AlarmOut)
async def close(alarm_id: uuid.UUID, body: CloseIn, s: Signed = Depends(require(Perm.ALARM_CLOSE))) -> AlarmOut:
    return await _done(s, await alarms.close(s.db, s.actor, alarm_id, body.outcome, body.note, body.version,
                                             body.duplicate_of))


@router.post("/{alarm_id}/reopen", response_model=AlarmOut)
async def reopen(alarm_id: uuid.UUID, body: ReopenIn, s: Signed = Depends(require(Perm.ALARM_REOPEN))) -> AlarmOut:
    return await _done(s, await alarms.reopen(s.db, s.actor, alarm_id, body.note, body.version))


@router.get("/{alarm_id}/journal", response_model=list[JournalOut])
async def journal(alarm_id: uuid.UUID, s: Signed = Depends(READ)) -> list:
    return await alarms.journal(s.db, s.actor, alarm_id)


@router.post("/{alarm_id}/journal", response_model=JournalOut, status_code=201)
async def add_journal(alarm_id: uuid.UUID, body: JournalIn, request: Request,
                      idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
                      s: Signed = Depends(HANDLE)) -> Response:
    key = idempotency.check_key(idempotency_key)
    sig = idempotency.signature("POST", request.url.path, body)
    if key:
        stored = await idempotency.lookup(s.db, s.user.id, key, sig)
        if stored:
            return JSONResponse(stored[1], status_code=stored[0])
    entry = await alarms.add_entry(s.db, s.actor, alarm_id, body.type, body.body, body.organization_visible)
    out = JournalOut.model_validate(entry).model_dump(mode="json")
    if key:
        await idempotency.store(s.db, s.user.id, s.actor.tenant_id, key, sig, 201, out)
    await s.db.commit()
    return JSONResponse(out, status_code=201)



