"""The investigation of a case (docs/DESIGN.md, *Cases: grouped at arrival*): it runs on the case's lead alarm,
with all the case's alarms as context.

An alarm that joins the case starts it: a follow-up of the lead's investigation that assesses the alarms still to
verify (a new investigation when the lead has none). While one runs, the alarms that arrive wait; when it ends, the
ones it did not assess are assessed together in one follow-up (`after_run`). No timer, never two runs on one case.
Only where the organization's investigations start on their own (setting `automatic`, its minimum severity applied
to the case's highest severity); otherwise the analyst starts them. A verdict waiting for the analyst is never
replaced by an automatic follow-up: the alarms that arrive wait for the decision (`after_decision`).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.ai import standing
from app.cases import assessed
from app.cases.membership import alarm_label, members, relead
from app.guardrails import rules as guardrail_rules
from app.models import AiRun, Alarm, Case
from app.models.connectors import SEVERITIES
from app.services import audit, history, working
from app.services.context import system_actor

LABEL = "automatic"


async def request_verdict(db: AsyncSession, case: Case) -> uuid.UUID | None:
    """The verdict of a case made of alarms already investigated: a new investigation, whatever its lead has. As
    `request_assessment`, only where the investigations start on their own."""
    return await request_assessment(db, case, new=True)


async def request_assessment(db: AsyncSession, case: Case, new: bool = False) -> uuid.UUID | None:
    """A run of the case's investigation for its alarms still to verify, if none is going on. Returns the run to hand
    to the workers once the caller commits, or None."""
    # The case row locked: the grouping, the end of a run and an analyst's decision never miss each other's alarms.
    case = await db.scalar(select(Case).where(Case.id == case.id).with_for_update()
                           .execution_options(populate_existing=True))
    if case is None or case.lead_alarm_id is None:
        return None
    lead = await db.get(Alarm, case.lead_alarm_id)
    if lead is None or lead.case_id != case.id or lead.state == "closed":
        lead = await relead(db, case)  # the investigation continues on the earliest open alarm
        if lead is None or lead.state == "closed":
            return None
    conf = await ai_settings.resolve(db, case.tenant_id, case.organization_id)
    if not conf.values["correlation"]["enabled"] or not conf.values["correlation"]["grouping"] or lead.duplicate_of is not None:
        return None  # a run is given no alarms to assess (app.cases.chains.candidates)
    auto = conf.values["automatic"]
    if not auto["enabled"] or SEVERITIES.index(case.severity) > SEVERITIES.index(auto["min_severity"]):
        return None
    busy = await db.scalar(select(AiRun.id).where(AiRun.alarm_id == lead.id,
                                                  AiRun.status.in_(("queued", "running"))).limit(1))
    if busy:
        return None  # it ends with after_run
    # Only the lead's latest investigation can be decided: an older one left open never blocks the case.
    latest = await db.scalar(select(AiRun).where(
        AiRun.alarm_id == lead.id, AiRun.kind == "investigation", standing.counts()).order_by(AiRun.created_at.desc()).limit(1))
    if not new and latest is not None and latest.review_state in ("awaiting", "needs_analyst"):
        return None  # the analyst decides first; after_decision assesses what arrived
    # Those the investigation was given are decided, linked or not: assessed again, they would start a run at every
    # approval.
    done = await assessed.seen(db, lead)
    pending = [a for a in await members(db, case.id)
               if a.id != lead.id and a.case_status == "to_verify" and str(a.id) not in done]
    current = None if new else await db.scalar(select(AiRun.investigation_id).where(
        AiRun.alarm_id == lead.id, AiRun.kind == "investigation").order_by(AiRun.created_at.desc()).limit(1))
    if current is not None and not pending:
        return None
    if not await working.organization_works(case.organization_id):
        return None  # nothing starts on its own
    holding = await guardrail_rules.active(db, case.organization_id, guardrail_rules.NO_AUTOMATIC)
    if await guardrail_rules.hold_automatic(db, holding, lead.id, case.id):
        return None
    question = None
    if current is not None:
        refs = ", ".join(alarm_label(a) for a in pending[:30])
        question = (f"New alarms grouped into the case, to assess: {refs}. Say for each whether it belongs to the "
                    "same threat (in `chain`) and update the verdict.")
    run_id = uuid.uuid4()
    try:
        async with db.begin_nested():  # one active run per alarm: a run started meanwhile wins
            db.add(AiRun(id=run_id, tenant_id=lead.tenant_id, organization_id=lead.organization_id, alarm_id=lead.id,
                         mode=conf.mode, trigger="automatic", status="queued", requested_label=LABEL,
                         kind="investigation", question=question, investigation_id=current or run_id))
            await db.flush()
    except IntegrityError:
        return None
    await audit.record(db, system_actor(), "ai.analysis.requested", tenant_id=lead.tenant_id, target_type="alarm",
                       target_id=lead.id, target_label=((lead.external_ref or "") + " " + lead.title[:200]).strip(),
                       changes={"mode": conf.mode, "run_id": str(run_id), "kind": "investigation",
                                "case_id": str(case.id), "pending": [str(a.id) for a in pending]})
    history.record(db, lead.tenant_id, lead.id, "investigation_requested", question or "", run_id=str(run_id), automatic=True)
    return run_id


async def after_run(db: AsyncSession, run: AiRun) -> uuid.UUID | None:
    """When a run of a case's lead ends: the alarms that joined meanwhile, and were not assessed, are assessed now."""
    alarm = await db.get(Alarm, run.alarm_id)
    if alarm is None or alarm.case_id is None:
        return None
    case = await db.scalar(select(Case).where(Case.id == alarm.case_id).with_for_update())
    if case is None or case.lead_alarm_id != alarm.id:
        return None
    chain = ((run.result or {}).get("verdict") or {}).get("chain")
    if not chain:
        return None  # the run was given no candidates (grouping off since): no automatic follow-up
    # The candidates the run was given count as seen, even when the model gave no chain: never a loop of follow-ups.
    given = assessed.in_chain(chain)
    conf = await ai_settings.resolve(db, case.tenant_id, case.organization_id)
    if len(given) >= conf.values["correlation"]["max_candidates"]:
        return None  # the run was full: the rest is the analyst's to request, never a loop of follow-ups
    waiting = [a for a in await members(db, case.id)
               if a.id != alarm.id and a.case_status == "to_verify" and str(a.id) not in given]
    if not waiting:
        return None
    return await request_assessment(db, case)


async def leads(db: AsyncSession, alarm_id: uuid.UUID) -> bool:
    """Whether the alarm leads its case: asked before a decision, which may close it and hand the case to another."""
    return await db.scalar(select(Case.id).where(Case.lead_alarm_id == alarm_id)) is not None


async def after_decision(db: AsyncSession, alarm_id: uuid.UUID, led: bool = False) -> uuid.UUID | None:
    """After the analyst approves or rejects the lead's verdict: the alarms that joined while it waited are assessed.
    `led`: the alarm led its case before the decision, which closed it."""
    alarm = await db.get(Alarm, alarm_id)
    if alarm is None or alarm.case_id is None:
        return None
    case = await db.get(Case, alarm.case_id)
    if case is None or (case.lead_alarm_id != alarm.id and not led):
        return None
    return await request_assessment(db, case)


__all__ = ["request_assessment", "request_verdict", "after_run", "after_decision", "leads"]
