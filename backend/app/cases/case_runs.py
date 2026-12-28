"""The investigation of a case (docs/DESIGN.md, *Cases: grouped at arrival*): it is about one of its alarms, the
most serious threat (app.cases.analyses), with all of them as context.

An alarm that joins the case starts it: a follow-up of its investigation that assesses the alarms still to
verify (a new investigation when it has none). While one runs, the alarms that arrive wait; when it ends, the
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
from app.cases.membership import alarm_label, main_alarm, members, set_main
from app.guardrails import rules as guardrail_rules
from app.models import AiRun, Case
from app.models.connectors import SEVERITIES
from app.services import audit, history, working
from app.services.context import system_actor

LABEL = "automatic"


async def request_verdict(db: AsyncSession, case: Case) -> uuid.UUID | None:
    """The verdict of a case made of alarms already investigated: a new investigation, whatever it has. As
    `request_assessment`, only where the investigations start on their own."""
    return await request_assessment(db, case, new=True)


async def request_assessment(db: AsyncSession, case: Case, new: bool = False) -> uuid.UUID | None:
    """A run of the case's investigation for its alarms still to verify, if none is going on. Returns the run to hand
    to the workers once the caller commits, or None."""
    # The case row locked: the grouping, the end of a run and an analyst's decision never miss each other's alarms.
    case = await db.scalar(select(Case).where(Case.id == case.id).with_for_update()
                           .execution_options(populate_existing=True))
    alarm = await main_alarm(db, case) if case is not None else None  # the investigation goes on from an open alarm
    if alarm is None or alarm.state == "closed":
        return None
    conf = await ai_settings.resolve(db, case.tenant_id, case.organization_id)
    if not conf.values["correlation"]["enabled"] or not conf.values["correlation"]["grouping"] or alarm.duplicate_of is not None:
        return None  # a run is given no alarms to assess (app.cases.chains.candidates)
    auto = conf.values["automatic"]
    if not auto["enabled"] or SEVERITIES.index(case.severity) > SEVERITIES.index(auto["min_severity"]):
        return None
    latest = await standing.latest(db, case_id=case.id)
    if await db.scalar(select(AiRun.id).where(AiRun.case_id == case.id, AiRun.status.in_(("queued", "running"))).limit(1)):
        return None  # it ends with after_run
    if not new and latest is not None and latest.review_state in ("awaiting", "needs_analyst"):
        return None  # the analyst decides first; after_decision assesses what arrived
    # Those the investigation was given are decided, linked or not: assessed again, they would start a run at every
    # approval. One about an alarm closed since does not go on: a new one begins, from an open alarm.
    goes_on = (not new and latest is not None and latest.alarm_id == alarm.id
               and latest.review_state != "superseded")
    done = await assessed.seen(db, case) if goes_on else set()
    pending = [a for a in await members(db, case.id)
               if a.id != alarm.id and a.case_status == "to_verify" and str(a.id) not in done]
    current = latest.investigation_id if goes_on else None
    if current is not None and not pending:
        return None
    if not await working.organization_works(case.organization_id):
        return None  # nothing starts on its own
    holding = await guardrail_rules.active(db, case.organization_id, guardrail_rules.NO_AUTOMATIC)
    if await guardrail_rules.hold_automatic(db, holding, alarm.id, case.id):
        return None
    question = None
    if current is not None:
        refs = ", ".join(alarm_label(a) for a in pending[:30])
        question = (f"New alarms grouped into the case, to assess: {refs}. Say for each whether it belongs to the "
                    "same threat (in `chain`) and update the verdict.")
    run_id = uuid.uuid4()
    try:
        async with db.begin_nested():  # one active run per case: a run started meanwhile wins
            db.add(AiRun(id=run_id, tenant_id=alarm.tenant_id, organization_id=alarm.organization_id, alarm_id=alarm.id,
                         mode=conf.mode, trigger="automatic", status="queued", requested_label=LABEL,
                         kind="investigation", case_id=case.id, question=question, investigation_id=current or run_id))
            await db.flush()
    except IntegrityError:
        return None
    await audit.record(db, system_actor(), "ai.analysis.requested", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=((alarm.external_ref or "") + " " + alarm.title[:200]).strip(),
                       changes={"mode": conf.mode, "run_id": str(run_id), "kind": "investigation",
                                "case_id": str(case.id), "pending": [str(a.id) for a in pending]})
    await set_main(db, case, alarm)
    history.record(db, alarm.tenant_id, alarm.id, "investigation_requested", question or "", run_id=str(run_id), automatic=True)
    return run_id


async def after_run(db: AsyncSession, run: AiRun) -> uuid.UUID | None:
    """When a run of a case ends: the alarms that joined meanwhile, and were not assessed, are assessed now."""
    case = await db.scalar(select(Case).where(Case.id == run.case_id).with_for_update()) if run.case_id else None
    if case is None:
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
               if a.id != run.alarm_id and a.case_status == "to_verify" and str(a.id) not in given]
    return await request_assessment(db, case) if waiting else None


async def after_decision(db: AsyncSession, case_id: uuid.UUID | None) -> uuid.UUID | None:
    """After the analyst approves or rejects the verdict of a case: the alarms that joined while it waited are assessed."""
    case = await db.get(Case, case_id) if case_id is not None else None
    return await request_assessment(db, case) if case is not None else None


__all__ = ["request_assessment", "request_verdict", "after_run", "after_decision"]
