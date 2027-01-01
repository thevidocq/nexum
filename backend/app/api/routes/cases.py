"""Cases: correlated alarms of one organization."""

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.ai import runs as inv_runs
from app.ai import settings as ai_settings
from app.api.deps import Signed, require
from app.api.schemas import BulkAction, BulkActOut, CaseJournalOut, NotAnalysedOut
from app.cases import actions as case_actions
from app.cases import bulk as case_bulk
from app.cases import candidates, coverage, elsewhere, left_out, service
from app.core.errors import Forbidden, Invalid
from app.core.permissions import Perm
from app.investigation.service import case_summaries, summaries
from app.models import Alarm, AlarmEntity, Case, Organization, User
from app.services import idempotency, list_order
from app.services.alarms import MAX_BULK
from app.sync import outbox

router = APIRouter(prefix="/api/v1", tags=["cases"])
READ = require(Perm.ALARM_READ)
HANDLE = require(Perm.ALARM_HANDLE)


class VersionIn(BaseModel):
    version: int


class ActionIn(VersionIn):
    action: Literal["take", "assign", "release", "state", "close", "reopen"]
    user_id: uuid.UUID | None = None
    state: str | None = Field(default=None, max_length=40)
    outcome: str | None = Field(default=None, max_length=40)
    note: str = Field(default="", max_length=20000)


class MergeIn(BaseModel):
    version: int
    other_id: uuid.UUID
    other_version: int


class AddIn(BaseModel):
    version: int
    alarm_id: uuid.UUID
    reopen: bool = False  # a closed case is opened again first, with the alarms closed with its outcome
    note: str = Field(default="", max_length=4000)  # why, in the timeline of those alarms


class CaseIn(BaseModel):
    alarm_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_BULK)
    name: str = Field(default="", max_length=200)
    owner_id: uuid.UUID | None = None
    note: str = Field(default="", max_length=4000)
    investigate: bool = False


class BulkCasesIn(BulkAction):
    case_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_BULK)


def _alarm(a: Alarm, inv: dict | None, refs: dict[uuid.UUID, str | None], updated: bool,
           seen: coverage.Coverage | None) -> dict[str, Any]:
    return {"id": str(a.id), "ref": a.external_ref, "title": a.title, "severity": a.severity, "state": a.state,
            "outcome": a.outcome, "rule_name": a.rule_name, "role": a.case_role, "mitre_tactics": a.mitre_tactics,
            "products": a.products, "first_event_at": a.first_event_at or a.created_at,
            "created_at": a.created_at, "investigation": inv, "case_status": a.case_status,
            "source_updated": updated,  # had its update: the approval of the case sends it no other
            "not_analysed": seen is not None and a.id in seen.not_analysed,
            # What its own analysis found (none: undetermined), when it is not the case's that is about it.
            "found": {"outcome": seen.found[a.id]} if seen is not None and a.id in seen.found else None,
            "duplicate_of": {"id": str(a.duplicate_of), "ref": refs.get(a.duplicate_of)} if a.duplicate_of else None}


def _owner(case: Case, names: dict[uuid.UUID | None, str | None]) -> dict[str, Any] | None:
    name = names.get(case.owner_id)
    return {"id": str(case.owner_id), "name": name} if name else None


def _filters(
    severity: list[str] = Query(default=[]),
    organization_id: list[uuid.UUID] | None = Query(None),
    connector_id: uuid.UUID | None = None,
    q: str | None = Query(None, max_length=200),
    since: datetime | None = Query(None, alias="from"),
    until: datetime | None = Query(None, alias="to"),
) -> dict[str, Any]:
    for v in (since, until):
        if v is not None and v.tzinfo is None:
            raise Invalid("invalid_time_range", "Times need a time zone (ISO 8601 with offset or Z).")
    if since and until and since >= until:
        raise Invalid("invalid_time_range", "The end of the time range is before its start.")
    return {"severity": severity or None, "organization_id": organization_id, "connector_id": connector_id, "q": q,
            "since": since, "until": until}


def _view(view: str = Query("open")) -> str:
    if view not in service.VIEWS:
        raise Invalid("invalid_view", "Unknown view.", field="view")
    return view


@router.get("/cases")
async def list_cases(view: str = Depends(_view), sort: str = Query(list_order.DEFAULT, max_length=20),
                     limit: int = Query(service.PAGE_LISTED, ge=1, le=service.MAX_LISTED),
                     filters: dict = Depends(_filters), s: Signed = Depends(READ)) -> list[dict[str, Any]]:
    """The first `limit` cases by view (awaiting | needs_analyst | failed | running: by its investigation; mine; open; all),
    with optional severity, organization, source, search and time-range filters; sorted by any column, as the alarm
    queue. How many there are: `/cases/counts`."""
    rows = await service.list_cases(s.db, s.actor, view=view, limit=limit,
                                    sort=list_order.allowed(sort, ai=s.actor.can(Perm.AI_USE)), **filters)
    found = await case_summaries(s.db, [c.id for c, _, _ in rows]) if s.actor.can(Perm.AI_USE) else {}
    names = dict((await s.db.execute(select(User.id, User.display_name).where(
        User.id.in_({c.owner_id for c, _, _ in rows if c.owner_id})))).tuples().all())
    return [{**service.view(case, org, alarms), "owner": _owner(case, names), "investigation": found.get(case.id)}
            for case, org, alarms in rows]


@router.post("/cases", status_code=201)
async def create(body: CaseIn, request: Request, s: Signed = Depends(HANDLE),
                 idempotency_key: str | None = Header(None, alias="Idempotency-Key")) -> Response:
    """A case built by hand from open alarms of one organization that are in no case. With `investigate`, the
    investigation starts; when it cannot (`investigation_refused`, its code), the case is created all the same."""
    if body.investigate and not s.actor.can(Perm.AI_USE):
        raise Forbidden("forbidden", "You cannot start investigations.")
    key = idempotency.check_key(idempotency_key)
    sig = idempotency.signature("POST", request.url.path, body)
    if key and (stored := await idempotency.lookup(s.db, s.user.id, key, sig)):
        return JSONResponse(stored[1], status_code=stored[0])
    case = await service.create(s.db, s.actor, body.alarm_ids, name=body.name,
                                owner_id=body.owner_id, note=body.note)
    started, refused = await case_bulk.investigate(s.db, s.actor, [case.id]) if body.investigate else ([], {})
    out = {"id": str(case.id), "ref": service.case_label(case), "investigation_refused": next(iter(refused.values()), None)}
    if key:
        await idempotency.store(s.db, s.user.id, s.actor.tenant_id, key, sig, 201, out)
    await s.db.commit()
    for run in started:
        await inv_runs.enqueue(run.id)
    return JSONResponse(out, status_code=201)


@router.get("/cases/severity-counts")
async def severity_counts(view: str = Depends(_view), filters: dict = Depends(_filters),
                          s: Signed = Depends(READ)) -> dict[str, int]:
    """The cases of a view per severity, for the severity menu: every filter but severity."""
    return await service.severity_counts(s.db, s.actor, view, **{**filters, "severity": None})


@router.get("/cases/counts")
async def counts(filters: dict = Depends(_filters), s: Signed = Depends(READ)) -> dict[str, int]:
    """The cases of every view, for the view menu: every filter but the view."""
    return await service.view_counts(s.db, s.actor, **filters)


@router.get("/cases/trend")
async def trend(organization_id: list[uuid.UUID] | None = Query(None), s: Signed = Depends(READ)) -> dict[str, Any]:
    """The band above the cases table: open cases by severity, to verify, opened and confirmed in 24 h."""
    return await service.trend(s.db, s.actor, organization_id)


class CaseIdsIn(BaseModel):
    case_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_BULK)


@router.post("/cases/not-analysed")
async def not_analysed(body: CaseIdsIn, s: Signed = Depends(HANDLE)) -> NotAnalysedOut:
    """Before closing these cases: their open alarms that no investigation has been about."""
    if not s.actor.can(Perm.AI_USE):
        return NotAnalysedOut(refs=[])
    alarms = [a for i in dict.fromkeys(body.case_ids)
              for a in await service.case_alarms(s.db, (await service.get_case(s.db, s.actor, i)).id)]
    return NotAnalysedOut.of(await coverage.not_analysed(s.db, alarms))


@router.post("/cases/bulk")
async def bulk(body: BulkCasesIn, s: Signed = Depends(HANDLE)) -> BulkActOut:
    """Act on a selection of cases (up to 100): investigate them, or assign or close all their open
    alarms. A case that cannot be acted on is skipped with its reason; the rest go ahead."""
    if body.action == "investigate":
        if not s.actor.can(Perm.AI_USE):
            raise Forbidden("forbidden", "You cannot start investigations.")
        started, skipped = await case_bulk.investigate(s.db, s.actor, body.case_ids)
        await s.db.commit()
        for run in started:
            await inv_runs.enqueue(run.id)
        return BulkActOut(done=len(started), skipped=skipped)
    done, skipped = await case_bulk.act(s.db, s.actor, body.action, body.case_ids, user_id=body.user_id,
                                        outcome=body.outcome, note=body.note or "")
    await s.db.commit()
    return BulkActOut(done=done, skipped=skipped)


async def _detail(s: Signed, case: Case) -> dict[str, Any]:
    org = await s.db.get(Organization, case.organization_id)
    alarms = await service.case_alarms(s.db, case.id)
    found = await summaries(s.db, [a.id for a in alarms]) if s.actor.can(Perm.AI_USE) else {}
    refs = {a.id: a.external_ref for a in alarms}
    updated = await outbox.updated(s.db, [a.id for a in alarms])
    seen = await coverage.of_case(s.db, case) if s.actor.can(Perm.AI_USE) else None
    ents: dict[tuple[str, str], dict[str, Any]] = {}
    for e in (await s.db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id.in_([a.id for a in alarms]))
                                 .order_by(AlarmEntity.type, AlarmEntity.value))).all():
        entry = ents.setdefault((e.type, e.value.lower()), {"type": e.type, "value": e.value, "alarms": [],
                                                            "duplicates": []})
        a = next(x for x in alarms if x.id == e.alarm_id)
        (entry["duplicates"] if a.duplicate_of else entry["alarms"]).append(str(a.id))
    order = {"account": 0, "user": 0, "mailbox": 0, "host": 1, "device": 1, "ip": 2}
    entities = sorted(ents.values(), key=lambda x: (order.get(x["type"], 3), -len(x["alarms"]), x["value"].lower()))
    products = list(dict.fromkeys(p for a in alarms if not a.duplicate_of for p in a.products or []))
    continues = await s.db.get(Case, case.continues_case_id) if case.continues_case_id else None
    conf = await ai_settings.resolve(s.db, case.tenant_id, case.organization_id)
    owner = await s.db.scalar(select(User.display_name).where(User.id == case.owner_id)) if case.owner_id else None
    return {**service.view(case, org.name if org else None, alarms), "owner": _owner(case, {case.owner_id: owner}),
            "investigation": (await case_summaries(s.db, [case.id])).get(case.id) if s.actor.can(Perm.AI_USE) else None,
            "same_attack": await elsewhere.same_attack(s.db, case) if s.actor.can(Perm.AI_USE) else [],
            "products": products, "entities": entities,
            "continues": {"id": str(continues.id), "ref": service.case_label(continues)} if continues else None,
            "merge_proposals": await service.merge_proposals(s.db, case),
            # What approving its verdict does: the update goes to every alarm it confirms, or to the main one only.
            "applies_verdict": conf.values["correlation"]["apply_verdict_to_case"],
            "drops_left_out": conf.values["guardrails"]["case_left_out"],
            "one_source": len({a.connector_id for a in alarms}) <= 1,
            "alarms": [_alarm(a, found.get(a.id), refs, a.id in updated, seen) for a in sorted(
                alarms, key=lambda x: x.first_event_at or x.created_at)]}


@router.get("/cases/{case_id}")
async def get_case(case_id: uuid.UUID, s: Signed = Depends(READ)) -> dict[str, Any]:
    return await _detail(s, await service.get_case(s.db, s.actor, case_id))


@router.post("/cases/{case_id}/actions")
async def act(case_id: uuid.UUID, body: ActionIn, s: Signed = Depends(HANDLE)) -> dict[str, Any]:
    """Take, assign, release, move or close the whole case: all its open alarms, or none. Reopen it: with the alarms
    closed with its outcome."""
    if body.action == "assign" and body.user_id is None:
        raise Invalid("invalid_assignee", "Choose who to assign it to.", field="user_id")
    case = await case_actions.act(s.db, s.actor, case_id, body.action, version=body.version, user_id=body.user_id,
                                  state=body.state, outcome=body.outcome, note=body.note)
    out = await _detail(s, case)
    await s.db.commit()
    return out


@router.get("/cases/{case_id}/journal", response_model=list[CaseJournalOut])
async def journal(case_id: uuid.UUID, s: Signed = Depends(READ)) -> list[CaseJournalOut]:
    """The timeline of the case: that of its alarms, each entry with its alarm."""
    return [CaseJournalOut.model_validate(e).model_copy(update={"alarm_ref": ref})
            for e, ref in await case_actions.journal(s.db, s.actor, case_id)]


@router.post("/cases/{case_id}/alarms/{alarm_id}/detach")
async def detach(case_id: uuid.UUID, alarm_id: uuid.UUID, body: VersionIn, s: Signed = Depends(HANDLE)) -> dict[str, Any]:
    case = await service.detach(s.db, s.actor, case_id, alarm_id, body.version)
    out = await _detail(s, case) if case else {"dissolved": True}
    started = left_out.started(s.db)
    await s.db.commit()
    for run_id in started:
        await inv_runs.enqueue(run_id)
    return out


@router.post("/cases/{case_id}/alarms")
async def add_alarm(case_id: uuid.UUID, body: AddIn, s: Signed = Depends(HANDLE)) -> dict[str, Any]:
    case = await case_actions.add_alarm(s.db, s.actor, case_id, body.alarm_id, body.version, reopen=body.reopen,
                                        note=body.note)
    out = await _detail(s, case)
    started = left_out.started(s.db)
    await s.db.commit()
    for run_id in started:
        await inv_runs.enqueue(run_id)
    return out


@router.get("/alarms/{alarm_id}/case-candidates")
async def case_candidates(alarm_id: uuid.UUID, q: str | None = Query(None, max_length=200),
                          s: Signed = Depends(HANDLE)) -> dict[str, Any]:
    """The cases the alarm can be added to: those that share something with it first, or what the search finds."""
    return await candidates.candidates(s.db, s.actor, alarm_id, q)


@router.post("/cases/{case_id}/merge")
async def merge(case_id: uuid.UUID, body: MergeIn, s: Signed = Depends(HANDLE)) -> dict[str, Any]:
    case = await service.merge(s.db, s.actor, case_id, body.other_id, body.version, body.other_version)
    out = await _detail(s, case)
    started = left_out.started(s.db)
    await s.db.commit()
    for run_id in started:
        await inv_runs.enqueue(run_id)
    return out


@router.post("/cases/{case_id}/merge-proposals/{proposal_id}/dismiss", status_code=204)
async def dismiss_merge(case_id: uuid.UUID, proposal_id: uuid.UUID, s: Signed = Depends(HANDLE)) -> Response:
    await service.dismiss_merge(s.db, s.actor, case_id, proposal_id)
    await s.db.commit()
    return Response(status_code=204)
