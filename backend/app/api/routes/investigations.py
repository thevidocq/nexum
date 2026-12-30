"""Investigations of an alarm by the agent, the analyst's review of them, and the review queue."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from app.ai import run_control, runs, turns
from app.api.deps import Signed, require
from app.api.schemas import Out
from app.cases import case_runs, left_out
from app.connectors.contract import SOAR
from app.core.errors import Forbidden, Invalid, NotFound
from app.core.permissions import Perm
from app.integrations import instances as integration_instances
from app.investigation import review, service, trace
from app.sync import outbox

router = APIRouter(prefix="/api/v1", tags=["investigations"])
HANDLE = require(Perm.ALARM_HANDLE)


class StepOut(Out):
    seq: int
    kind: str
    status: str
    data: dict[str, Any]
    version: int
    created_at: datetime


class InvestigationOut(Out):
    id: uuid.UUID
    alarm_id: uuid.UUID  # what it is about; of a case, its main alarm
    case_id: uuid.UUID | None = None  # it gives the verdict of this case
    trigger: str
    status: str
    mode: str
    question: str | None
    investigation_id: uuid.UUID
    provider_name: str | None  # the language model that answered (its provider's name then, and the model)
    model: str | None
    prompts: dict[str, Any] | None = None  # the customized prompts it used, with their versions
    result: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    input_tokens: int
    output_tokens: int
    requested_label: str
    created_at: datetime
    started_at: datetime | None
    not_before: datetime | None = None  # queued: it waits until then for room within the usage limits
    finished_at: datetime | None
    review_state: str | None
    reviewed_label: str | None
    reviewed_at: datetime | None
    review_reason: str | None
    approved_update: dict[str, Any] | None
    version: int
    steps: list[StepOut] = []
    source_updates: list[dict[str, Any]] = []  # one per alarm it was sent for: ref, status, attempts, sent_at, last_error_code
    source_update_policy: str | None = None  # approval | automatic | never
    source_accepts_updates: bool | None = None
    closes_on_approval: str | None = None  # source | nexum | off
    analyses: list[dict[str, Any]] = []  # a case's run: its alarms, and how the investigation of each goes
    queue: dict[str, int] | None = None  # queued: its place {position, total}
    activity: dict[str, Any] | None = None  # running: what the run is doing now {kind, detail, since}


def _ai(s: Signed) -> None:
    if not s.actor.can(Perm.AI_USE):
        raise Forbidden("forbidden", "You cannot use the AI analysis.")


@router.get("/alarms/{alarm_id}/investigations", response_model=list[InvestigationOut])
async def list_investigations(alarm_id: uuid.UUID, s: Signed = Depends(require(Perm.ALARM_READ))) -> list[InvestigationOut]:
    if not s.actor.can(Perm.AI_USE):
        return []
    return await _shown(await service.list_with_steps(s.db, s.actor, alarm_id))


@router.get("/cases/{case_id}/investigations", response_model=list[InvestigationOut])
async def list_case_investigations(case_id: uuid.UUID, s: Signed = Depends(require(Perm.ALARM_READ))) -> list[InvestigationOut]:
    """The investigations that give the verdict of the case, newest first. Each is read, approved, rejected or stopped at the
    address of the alarm it is about (`alarm_id`)."""
    if not s.actor.can(Perm.AI_USE):
        return []
    return await _shown(await service.of_case(s.db, s.actor, case_id))


async def _shown(found: service.Investigations) -> list[InvestigationOut]:
    live = await run_control.activities([run.id for run, _ in found.runs if run.status == "running"])
    analyses = [a for listed in found.analyses.values() for a in listed]
    places = await turns.places([run.id for run, _ in found.runs if run.status == "queued"]
                                + [uuid.UUID(a["run_id"]) for a in analyses if a["status"] == "queued"])
    for a in analyses:
        a["queue"] = places.get(uuid.UUID(a["run_id"])) if a["run_id"] else None
    return [InvestigationOut.model_validate(run).model_copy(update={
        "steps": [StepOut.model_validate(x) for x in steps],
        "source_updates": [outbox.view(item, ref) for item, ref in found.updates.get(run.id, [])],
        "source_update_policy": found.policy, "source_accepts_updates": found.source_accepts_updates,
        "closes_on_approval": found.closes,
        "analyses": found.analyses.get(run.id, []), "queue": places.get(run.id), "activity": live.get(run.id)})
        for run, steps in found.runs]


class ExchangeOut(Out):
    party: str  # alarm | model | check | source | integration | related | knowledge
    started_at: datetime
    ended_at: datetime | None
    status: str
    seq: int | None
    purpose: str | None
    integration: str | None
    detail: str | None
    model: str | None
    input_tokens: int
    output_tokens: int
    error_code: str | None


class ReachableOut(BaseModel):
    """An integration the agent can ask: those in use now while it runs, then those it asked."""
    name: str
    product: str
    type: str


class TraceOut(BaseModel):
    now: datetime  # the server's clock: the page counts what is going on from it
    started_at: datetime | None
    finished_at: datetime | None
    exchanges: list[ExchangeOut]
    integrations: list[ReachableOut]


@router.get("/alarms/{alarm_id}/investigations/{run_id}/trace", response_model=TraceOut)
async def read_trace(alarm_id: uuid.UUID, run_id: uuid.UUID, s: Signed = Depends(require(Perm.ALARM_READ))) -> TraceOut:
    """Who the agent talked to in this run, when and at what cost; the content is in the run's steps."""
    _ai(s)
    found = await service.list_with_steps(s.db, s.actor, alarm_id)
    run, steps = next(((r, x) for r, x in found.runs if r.id == run_id), (None, []))
    if run is None:
        raise NotFound("investigation_not_found", "Investigation not found.")
    live = await run_control.activities([run.id]) if run.status == "running" else {}
    reachable = {x.data["integration"]: ReachableOut(name=x.data["integration"], product=x.data["product"],
                                                              type=x.data["type"])
                 for x in steps if x.kind == "lookup"}
    if run.status == "running":
        for i, c in await integration_instances.usable(s.db, run.organization_id):
            if c.manifest.type != SOAR:  # playbooks are the analyst's
                reachable[i.name] = ReachableOut(name=i.name, product=c.manifest.label, type=c.manifest.type)
    integrations = sorted(reachable.values(), key=lambda x: x.name.lower())
    return TraceOut(now=datetime.now(UTC), integrations=integrations, started_at=run.started_at, finished_at=run.finished_at,
                    exchanges=[ExchangeOut.model_validate(e) for e in await trace.of_run(s.db, run, steps, live.get(run.id))])


class StartIn(BaseModel):
    request: str | None = Field(None, max_length=4000)  # a follow-up request; none: a new investigation


class StartCaseIn(StartIn):
    whole_case: bool = False  # from the beginning: its alarms again too


@router.post("/alarms/{alarm_id}/investigations", response_model=InvestigationOut, status_code=201)
async def start_investigation(alarm_id: uuid.UUID, body: StartIn | None = None,
                              s: Signed = Depends(require(Perm.AI_USE))) -> InvestigationOut:
    """Of the alarm alone; one of a case is decided with it."""
    if body and body.request is not None:
        run = await review.follow_up(s.db, s.actor, alarm_id, body.request)
    else:
        run = await service.start(s.db, s.actor, alarm_id)
    await s.db.commit()
    await runs.enqueue(run.id)
    return InvestigationOut.model_validate(run)


@router.post("/cases/{case_id}/investigations", response_model=InvestigationOut, status_code=201)
async def start_case_investigation(case_id: uuid.UUID, body: StartCaseIn | None = None,
                                   s: Signed = Depends(require(Perm.AI_USE))) -> InvestigationOut:
    """The verdict of the case: a new investigation, or a request on the one it has."""
    body = body or StartCaseIn()
    if body.request is not None and not body.request.strip():
        raise Invalid("investigation_request_required", "Write what the agent should look into.")
    run, others = await service.start_case(s.db, s.actor, case_id, whole=body.whole_case,
                                           question=body.request.strip() if body.request else None)
    await s.db.commit()
    for run_id in (*others, run.id):
        await runs.enqueue(run_id)
    return InvestigationOut.model_validate(run)


class BulkStartIn(BaseModel):
    alarm_ids: list[uuid.UUID] = Field(min_length=1, max_length=service.MAX_BULK)


class BulkStartOut(BaseModel):
    started: int
    skipped: dict[str, str]  # alarm id → error code (e.g. ai_analysis_running)


@router.post("/investigations/bulk", response_model=BulkStartOut)
async def start_investigations(body: BulkStartIn, s: Signed = Depends(require(Perm.AI_USE))) -> BulkStartOut:
    """Investigations of the alarms selected in the queue (up to 100); an alarm that cannot start is skipped."""
    started, skipped = await service.start_many(s.db, s.actor, body.alarm_ids)
    await s.db.commit()
    for run in started:
        await runs.enqueue(run.id)
    return BulkStartOut(started=len(started), skipped=skipped)


class ApproveIn(BaseModel):
    version: int
    comment: str | None = Field(None, max_length=8000)  # none: as proposed
    acknowledge_check: bool = False  # the analyst has seen the issues of the verdict check (needed in block mode)
    # Of a case: the alarms to verify the analyst confirms in the case (none: as the verdict links them).
    case_alarms: list[uuid.UUID] | None = Field(None, max_length=200)
    # Of a case: the alarms to verify the analyst takes out of the case (the others follow the verdict).
    case_alarms_out: list[uuid.UUID] | None = Field(None, max_length=200)


@router.post("/alarms/{alarm_id}/investigations/{run_id}/approve", status_code=204)
async def approve(alarm_id: uuid.UUID, run_id: uuid.UUID, body: ApproveIn, s: Signed = Depends(HANDLE)) -> Response:
    _ai(s)
    case_id = await review.case_of(s.db, run_id)
    await review.approve(s.db, s.actor, alarm_id, run_id, body.version, body.comment, body.acknowledge_check,
                         body.case_alarms, body.case_alarms_out)
    follow = await case_runs.after_decision(s.db, case_id)  # alarms that joined the case while the verdict waited
    started = left_out.started(s.db)
    await s.db.commit()
    for run_id_ in (follow, *started):
        if run_id_:
            await runs.enqueue(run_id_)
    return Response(status_code=204)


class RejectIn(BaseModel):
    version: int
    reason: str = Field(max_length=2000)
    investigate_again: bool = False


@router.post("/alarms/{alarm_id}/investigations/{run_id}/reject", status_code=204)
async def reject(alarm_id: uuid.UUID, run_id: uuid.UUID, body: RejectIn, s: Signed = Depends(HANDLE)) -> Response:
    _ai(s)
    again = await review.reject(s.db, s.actor, alarm_id, run_id, body.version, body.reason, body.investigate_again)
    # Rejected without a new run: the alarms that joined the case while the verdict waited are assessed now.
    follow = await case_runs.after_decision(s.db, await review.case_of(s.db, run_id)) if again is None else None
    await s.db.commit()
    for run_id_ in (again.id if again is not None else None, follow):
        if run_id_:
            await runs.enqueue(run_id_)
    return Response(status_code=204)


class RunHeldIn(BaseModel):
    version: int
    query: str | None = Field(None, max_length=8000)  # none: as proposed


@router.post("/alarms/{alarm_id}/investigations/{run_id}/steps/{seq}/run", response_model=StepOut)
async def run_held(alarm_id: uuid.UUID, run_id: uuid.UUID, seq: int, body: RunHeldIn,
                   s: Signed = Depends(HANDLE)) -> StepOut:
    _ai(s)
    step = await review.run_held(s.db, s.actor, alarm_id, run_id, seq, body.version, body.query)
    out = StepOut.model_validate(step)
    await s.db.commit()
    return out


class VersionIn(BaseModel):
    version: int


@router.post("/alarms/{alarm_id}/investigations/{run_id}/steps/{seq}/dismiss", status_code=204)
async def dismiss_held(alarm_id: uuid.UUID, run_id: uuid.UUID, seq: int, body: VersionIn,
                       s: Signed = Depends(HANDLE)) -> Response:
    _ai(s)
    await review.dismiss_held(s.db, s.actor, alarm_id, run_id, seq, body.version)
    await s.db.commit()
    return Response(status_code=204)


@router.post("/alarms/{alarm_id}/investigations/{run_id}/stop", status_code=204)
async def stop_investigation(alarm_id: uuid.UUID, run_id: uuid.UUID, s: Signed = Depends(require(Perm.AI_USE))) -> Response:
    """Stop the investigation in progress (queued: at once; running: within seconds, by its worker)."""
    await review.stop(s.db, s.actor, alarm_id, run_id)
    await s.db.commit()
    return Response(status_code=204)


@router.post("/alarms/{alarm_id}/source-updates/{item_id}/resend", status_code=204)
async def resend_update(alarm_id: uuid.UUID, item_id: uuid.UUID, body: VersionIn,
                        s: Signed = Depends(HANDLE)) -> Response:
    _ai(s)
    await outbox.resend(s.db, s.actor, alarm_id, item_id, body.version, "source_update")
    await s.db.commit()
    return Response(status_code=204)


class ReviewItemOut(BaseModel):
    alarm_id: uuid.UUID
    title: str
    severity: str
    state: str
    external_ref: str | None
    organization: str
    alarm_created_at: datetime
    investigation: InvestigationOut
    triage: dict[str, Any] | None = None


@router.get("/review", response_model=list[ReviewItemOut])
async def review_queue(view: str = Query("awaiting"), s: Signed = Depends(require(Perm.ALARM_READ))) -> list[ReviewItemOut]:
    if not s.actor.can(Perm.AI_USE):
        return []
    return [ReviewItemOut(alarm_id=i.alarm.id, title=i.alarm.title, severity=i.alarm.severity, state=i.alarm.state,
                          external_ref=i.alarm.external_ref, organization=i.organization,
                          alarm_created_at=i.alarm.created_at, investigation=InvestigationOut.model_validate(i.run),
                          triage=i.triage)
            for i in await review.queue(s.db, s.actor, view)]


@router.get("/review/counts", response_model=dict[str, int])
async def review_counts(s: Signed = Depends(require(Perm.ALARM_READ))) -> dict[str, int]:
    if not s.actor.can(Perm.AI_USE):
        return {v: 0 for v in review.VIEWS}
    return await review.counts(s.db, s.actor)
