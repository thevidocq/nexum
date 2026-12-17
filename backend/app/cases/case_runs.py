"""The investigation of a case (docs/DESIGN.md, *Cases: grouped at arrival*): it runs on the case's lead alarm,
with all the case's alarms as context.

An alarm that joins the case starts it: a follow-up of the lead's investigation that assesses the alarms still to
verify (a new investigation when the lead has none). While one runs, the alarms that arrive wait; when it ends, the
ones it did not assess are assessed together in one follow-up (`after_run`). No timer, never two runs on one case.
Only where the organization's investigations start on their own (setting `automatic`); otherwise the analyst starts
them.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.cases.membership import alarm_label, members
from app.models import AiRun, Alarm, Case
from app.services import audit
from app.services.context import system_actor

LABEL = "automatic"


async def request_assessment(db: AsyncSession, case: Case) -> uuid.UUID | None:
    """A run of the case's investigation for its alarms still to verify, if none is going on. Returns the run to hand
    to the workers once the caller commits, or None."""
    if case.lead_alarm_id is None:
        return None
    lead = await db.get(Alarm, case.lead_alarm_id)
    if lead is None or lead.state == "closed":
        return None
    conf = await ai_settings.resolve(db, case.tenant_id, case.organization_id)
    if not conf.values["automatic"]["enabled"]:
        return None
    busy = await db.scalar(select(AiRun.id).where(AiRun.alarm_id == lead.id, AiRun.status.in_(("queued", "running"))))
    if busy:
        return None  # it ends with after_run
    pending = [a for a in await members(db, case.id) if a.id != lead.id and a.case_status == "to_verify"]
    current = await db.scalar(select(AiRun.investigation_id).where(
        AiRun.alarm_id == lead.id, AiRun.kind == "investigation").order_by(AiRun.created_at.desc()).limit(1))
    if current is not None and not pending:
        return None
    question = None
    if current is not None:
        refs = ", ".join(alarm_label(a) for a in pending[:30])
        question = (f"New alarms grouped into the case, to assess: {refs}. Say for each whether it belongs to the "
                    "same threat (in `chain`) and update the verdict.")
    run_id = uuid.uuid4()
    db.add(AiRun(id=run_id, tenant_id=lead.tenant_id, organization_id=lead.organization_id, alarm_id=lead.id,
                 mode=conf.mode, trigger="automatic", status="queued", requested_label=LABEL, kind="investigation",
                 question=question, investigation_id=current or run_id))
    await db.flush()
    await audit.record(db, system_actor(), "ai.analysis.requested", tenant_id=lead.tenant_id, target_type="alarm",
                       target_id=lead.id, target_label=((lead.external_ref or "") + " " + lead.title[:200]).strip(),
                       changes={"mode": conf.mode, "run_id": str(run_id), "kind": "investigation",
                                "case_id": str(case.id), "pending": [str(a.id) for a in pending]})
    return run_id


async def after_run(db: AsyncSession, run: AiRun) -> uuid.UUID | None:
    """When a run of a case's lead ends: the alarms that joined meanwhile, and were not assessed, are assessed now."""
    alarm = await db.get(Alarm, run.alarm_id)
    if alarm is None or alarm.case_id is None:
        return None
    case = await db.get(Case, alarm.case_id)
    if case is None or case.lead_alarm_id != alarm.id:
        return None
    chain = ((run.result or {}).get("verdict") or {}).get("chain") or {}
    assessed = {str(x) for x in chain.get("assessed") or []}
    conf = await ai_settings.resolve(db, case.tenant_id, case.organization_id)
    if len(assessed) >= conf.values["correlation"]["max_candidates"]:
        return None  # the run was full: the rest is the analyst's to request, never a loop of follow-ups
    waiting = [a for a in await members(db, case.id)
               if a.id != alarm.id and a.case_status == "to_verify" and str(a.id) not in assessed]
    if not waiting:
        return None
    return await request_assessment(db, case)


__all__ = ["request_assessment", "after_run"]
