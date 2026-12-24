"""Cases: correlated alarms of one organization."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.ai import runs as inv_runs
from app.ai import settings as ai_settings
from app.api.deps import Signed, require
from app.api.schemas import BulkAction, BulkActOut
from app.cases import bulk as case_bulk
from app.cases import service
from app.core.errors import Forbidden, Invalid
from app.core.permissions import Perm
from app.domain.alarm_states import OPEN_STATES
from app.investigation.service import summaries
from app.models import Alarm, AlarmEntity, Case, Organization, User
from app.services import list_order
from app.services.alarms import MAX_BULK

router = APIRouter(prefix="/api/v1", tags=["cases"])
READ = require(Perm.ALARM_READ)
HANDLE = require(Perm.ALARM_HANDLE)


class VersionIn(BaseModel):
    version: int


class MergeIn(BaseModel):
    version: int
    other_id: uuid.UUID
    other_version: int


class AddIn(BaseModel):
    version: int
    alarm_id: uuid.UUID


class BulkCasesIn(BulkAction):
    case_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_BULK)


CASE_VIEWS = ("to_verify", "awaiting", "needs_analyst", "failed", "running", "open", "mine", "all")


def _alarm(a: Alarm, inv: dict | None, refs: dict[uuid.UUID, str | None]) -> dict[str, Any]:
    return {"id": str(a.id), "ref": a.external_ref, "title": a.title, "severity": a.severity, "state": a.state,
            "outcome": a.outcome, "rule_name": a.rule_name, "role": a.case_role, "mitre_tactics": a.mitre_tactics,
            "products": a.products, "first_event_at": a.first_event_at or a.created_at,
            "created_at": a.created_at, "investigation": inv, "case_status": a.case_status,
            "duplicate_of": {"id": str(a.duplicate_of), "ref": refs.get(a.duplicate_of)} if a.duplicate_of else None}


async def _lead(s: Signed, case: Case, alarms: list[Alarm], found: dict) -> dict[str, Any] | None:
    lead = next((a for a in alarms if a.id == case.lead_alarm_id), None)
    if lead is None:
        return None
    owner = await s.db.scalar(select(User.display_name).where(User.id == lead.owner_id)) if lead.owner_id else None
    return {"id": str(lead.id), "ref": lead.external_ref, "state": lead.state, "outcome": lead.outcome,
            "owner": {"id": str(lead.owner_id), "name": owner} if lead.owner_id and owner else None,
            "version": lead.version, "investigation": found.get(lead.id)}


def _in_view(view: str, item: dict[str, Any], user_id: uuid.UUID | None) -> bool:
    lead = item["lead"] or {}
    inv = lead.get("investigation") or {}
    is_open = lead.get("state") in OPEN_STATES
    if view in ("awaiting", "needs_analyst"):
        return is_open and inv.get("status") == "succeeded" and inv.get("review_state") == view
    if view == "failed":
        return is_open and inv.get("status") == "failed"
    if view == "running":
        return is_open and inv.get("status") in ("queued", "running")
    if view == "to_verify":
        return is_open and (item.get("status") == "to_verify" or item.get("to_verify", 0) > 0)
    if view == "mine":
        return is_open and (lead.get("owner") or {}).get("id") == str(user_id)
    return True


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


async def _listed(s: Signed, view: str, **filters: Any) -> list[dict[str, Any]]:
    if view not in CASE_VIEWS:
        raise Invalid("invalid_view", "Unknown view.", field="view")
    rows = await service.list_cases(s.db, s.actor, open_only=view != "all", **filters)
    leads = [c.lead_alarm_id for c, _, _ in rows if c.lead_alarm_id]
    found = await summaries(s.db, leads) if s.actor.can(Perm.AI_USE) else {}
    items = [{**service.view(case, org, alarms), "lead": await _lead(s, case, alarms, found)} for case, org, alarms in rows]
    return [i for i in items if _in_view(view, i, s.actor.user_id)]


@router.get("/cases")
async def list_cases(view: str = Query("open"), sort: str = Query(list_order.DEFAULT, max_length=20),
                     filters: dict = Depends(_filters), s: Signed = Depends(READ)) -> list[dict[str, Any]]:
    """Cases by view (awaiting | needs_analyst | failed | running: by the lead alarm's investigation; mine: the lead alarm
    is mine; open: at least one open alarm; all), with optional severity, organization, source, search and time-range
    filters; sorted by any column, as the alarm queue."""
    return await _listed(s, view, sort=list_order.allowed(sort, ai=s.actor.can(Perm.AI_USE)), **filters)


@router.get("/cases/severity-counts")
async def severity_counts(view: str = Query("open"), filters: dict = Depends(_filters),
                          s: Signed = Depends(READ)) -> dict[str, int]:
    """The cases of a view per severity, for the severity menu: every filter but severity."""
    items = await _listed(s, view, **{**filters, "severity": None})
    return {sev: sum(i["severity"] == sev for i in items) for sev in service.SEVERITIES}


@router.get("/cases/counts")
async def counts(filters: dict = Depends(_filters), s: Signed = Depends(READ)) -> dict[str, int]:
    """The cases of every view, for the view menu: every filter but the view."""
    items = await _listed(s, "open", **filters)
    return {**{v: sum(_in_view(v, i, s.actor.user_id) for i in items) for v in CASE_VIEWS if v != "all"},
            "all": await service.count_all(s.db, s.actor, **filters)}


@router.get("/cases/trend")
async def trend(organization_id: list[uuid.UUID] | None = Query(None), s: Signed = Depends(READ)) -> dict[str, Any]:
    """The band above the cases table: open cases by severity, to verify, opened and confirmed in 24 h."""
    return await service.trend(s.db, s.actor, organization_id)


@router.post("/cases/bulk")
async def bulk(body: BulkCasesIn, s: Signed = Depends(HANDLE)) -> BulkActOut:
    """Act on a selection of cases (up to 100): investigate their lead alarms, or assign or close all their open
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
    ents: dict[tuple[str, str], dict[str, Any]] = {}
    for e in (await s.db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id.in_([a.id for a in alarms]))
                                 .order_by(AlarmEntity.type, AlarmEntity.value))).all():
        entry = ents.setdefault((e.type, e.value.lower()), {"type": e.type, "value": e.value, "alarms": [],
                                                            "duplicates": []})
        a = next(x for x in alarms if x.id == e.alarm_id)
        (entry["duplicates"] if a.duplicate_of else entry["alarms"]).append(a.external_ref or str(a.id))
    order = {"account": 0, "user": 0, "mailbox": 0, "host": 1, "device": 1, "ip": 2}
    entities = sorted(ents.values(), key=lambda x: (order.get(x["type"], 3), -len(x["alarms"]), x["value"].lower()))
    products = list(dict.fromkeys(p for a in alarms if not a.duplicate_of for p in a.products or []))
    continues = await s.db.get(Case, case.continues_case_id) if case.continues_case_id else None
    conf = await ai_settings.resolve(s.db, case.tenant_id, case.organization_id)
    return {**service.view(case, org.name if org else None, alarms), "lead": await _lead(s, case, alarms, found),
            "products": products, "entities": entities,
            "continues": {"id": str(continues.id), "ref": service.case_label(continues)} if continues else None,
            "merge_proposals": await service.merge_proposals(s.db, case),
            # What approving the lead's verdict does: the update goes to every alarm it confirms, or to the lead's only.
            "applies_verdict": conf.values["correlation"]["apply_verdict_to_case"],
            "drops_left_out": conf.values["guardrails"]["case_left_out"],
            "one_source": len({a.connector_id for a in alarms}) <= 1,
            "alarms": [_alarm(a, found.get(a.id), refs) for a in sorted(
                alarms, key=lambda x: x.first_event_at or x.created_at)]}


@router.get("/cases/{case_id}")
async def get_case(case_id: uuid.UUID, s: Signed = Depends(READ)) -> dict[str, Any]:
    return await _detail(s, await service.get_case(s.db, s.actor, case_id))


@router.post("/cases/{case_id}/alarms/{alarm_id}/detach")
async def detach(case_id: uuid.UUID, alarm_id: uuid.UUID, body: VersionIn, s: Signed = Depends(HANDLE)) -> dict[str, Any]:
    case = await service.detach(s.db, s.actor, case_id, alarm_id, body.version)
    out = await _detail(s, case) if case else {"dissolved": True}
    await s.db.commit()
    return out


@router.post("/cases/{case_id}/alarms")
async def add_alarm(case_id: uuid.UUID, body: AddIn, s: Signed = Depends(HANDLE)) -> dict[str, Any]:
    case = await service.add_alarm(s.db, s.actor, case_id, body.alarm_id, body.version)
    out = await _detail(s, case)
    await s.db.commit()
    return out


@router.post("/cases/{case_id}/merge")
async def merge(case_id: uuid.UUID, body: MergeIn, s: Signed = Depends(HANDLE)) -> dict[str, Any]:
    case = await service.merge(s.db, s.actor, case_id, body.other_id, body.version, body.other_version)
    out = await _detail(s, case)
    await s.db.commit()
    return out


@router.post("/cases/{case_id}/merge-proposals/{proposal_id}/dismiss", status_code=204)
async def dismiss_merge(case_id: uuid.UUID, proposal_id: uuid.UUID, s: Signed = Depends(HANDLE)) -> Response:
    await service.dismiss_merge(s.db, s.actor, case_id, proposal_id)
    await s.db.commit()
    return Response(status_code=204)
