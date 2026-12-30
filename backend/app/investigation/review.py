"""The analyst's side of an investigation: approve or reject the proposed verdict, run or dismiss a held query,
request a follow-up, and the review queue (docs/DESIGN.md, *Review*).

Approval records the verdict and the source update as approved (the proposal or the analyst's edit) and, unless the
organization's approval policy says the analyst updates the source, queues the update in the outbox in the same
transaction (app.sync.outbox). The policy may also approve benign verdicts on its own (`auto_approve`). The
incident's closure is always the analyst's own action.
Every decision is a conditional update on the run's or the step's `version`, with its audit record.
"""

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, exists, func, not_, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import run_control, runs, standing
from app.ai import settings as ai_settings
from app.cases import analyses, chains, closing, duplicates
from app.cases.locks import lock_with_case
from app.connectors import registry
from app.core.errors import Conflict, Invalid, NotFound
from app.domain.alarm_states import OPEN_STATES
from app.guardrails import events as guardrail_events
from app.guardrails import rules as guardrail_rules
from app.investigation.source_query import run_query
from app.investigation.tools import UNDETERMINED
from app.models import AiRun, Alarm, Case, Connector, InvestigationStep, JournalEntry, Organization
from app.services import audit, history, working
from app.services.alarm_queries import get_alarm, scoped
from app.services.context import Actor, system_actor
from app.sync import outbox

SAMPLE_ROWS = 50  # as many as the agent is given: the verdict check reads the same rows
CELL_CHARS = 300
VIEWS = ("awaiting", "needs_analyst", "running", "approved_today", "all")
AUTO_OUTCOMES = ("benign", "false_positive")  # the only verdicts the approval policy may approve on its own
POLICY_LABEL = "Approval policy"
OPEN_REVIEW = ("awaiting", "needs_analyst")


def now() -> datetime:
    return datetime.now(UTC)


def result_data(columns: list[str], rows: list[list[Any]], truncated: bool, open_url: str | None) -> dict[str, Any]:
    """What a query step keeps of its result: columns, row count and a bounded sample."""
    def cell(v: Any) -> Any:
        return v[:CELL_CHARS] + "…" if isinstance(v, str) and len(v) > CELL_CHARS else v
    return {"columns": columns, "row_count": len(rows), "truncated": truncated,
            "sample": [[cell(c) for c in r] for r in rows[:SAMPLE_ROWS]], "open_url": open_url}


def _label(alarm: Alarm) -> str:
    return ((alarm.external_ref or "") + " " + alarm.title[:200]).strip()


async def _latest(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, run_id: uuid.UUID, *,
                  to_decide: bool = False) -> tuple[Alarm, AiRun]:
    """The alarm and its investigation run; only the latest run of the alarm, or of the case when it is a case's, can be
    decided on (a follow-up that failed takes nothing away from the verdict before it)."""
    alarm = await get_alarm(db, actor, alarm_id)
    found = select(AiRun).where(AiRun.id == run_id, AiRun.alarm_id == alarm.id, AiRun.kind == "investigation")
    run = await db.scalar(found)
    if run is None:
        raise NotFound("investigation_not_found", "Investigation not found.")
    if to_decide:  # the case and its alarms before the run (app/cases/locks.py), then the run and the alarm as they are now
        await lock_with_case(db, alarm.id, run.case_id)
        run = await db.scalar(found.execution_options(populate_existing=True))
        await db.refresh(alarm)
        if run is None:
            raise NotFound("investigation_not_found", "Investigation not found.")
    latest = await db.scalar(select(AiRun.id).where(standing.of(alarm.id, run.case_id), AiRun.kind == "investigation",
                                                    not_(standing.failed_follow_up()))
                             .order_by(AiRun.created_at.desc()).limit(1))
    if latest != run.id:
        raise Conflict("investigation_superseded", "A newer investigation of this alarm exists.")
    return alarm, run


async def case_of(db: AsyncSession, run_id: uuid.UUID) -> uuid.UUID | None:
    """The case the run gives the verdict of."""
    return await db.scalar(select(AiRun.case_id).where(AiRun.id == run_id))


async def _decide(db: AsyncSession, run: AiRun, version: int, values: dict[str, Any]) -> None:
    res = await db.execute(update(AiRun).where(AiRun.id == run.id, AiRun.version == version,
                                               AiRun.review_state.in_(OPEN_REVIEW))
                           .values(**values, version=AiRun.version + 1))
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This investigation was changed by someone else. Reload and try again.")
    await standing.settle(db, run.investigation_id)


async def approve(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, run_id: uuid.UUID, version: int,
                  comment: str | None, acknowledge_check: bool = False,
                  case_alarms: list[uuid.UUID] | None = None, case_alarms_out: list[uuid.UUID] | None = None) -> None:
    """Approve the proposed verdict and source update, as proposed or as edited by the analyst. A verdict the check
    flagged in block mode needs the analyst to acknowledge the issues. Of a case, the approval confirms it:
    `case_alarms`, the analyst's choice among its alarms to verify (none: as the verdict links them)."""
    alarm, run = await _latest(db, actor, alarm_id, run_id, to_decide=True)
    verdict = (run.result or {}).get("verdict")
    if run.status != "succeeded" or not verdict:
        raise Invalid("investigation_no_verdict", "This investigation has no verdict to approve.")
    check = verdict.get("check") or {}
    flagged = check.get("status") == "issues"
    if flagged and check.get("mode") == "block" and not acknowledge_check:
        raise Invalid("verdict_check_unacknowledged", "The verdict check reported issues: acknowledge them to approve.")
    proposed = verdict.get("source_update") or {}
    final = {"comment": (comment if comment is not None else proposed.get("comment") or "").strip()[:8000]}
    if not final["comment"]:
        raise Invalid("investigation_comment_required", "The comment for the source is required.")
    final["edited"] = final["comment"] != (proposed.get("comment") or "").strip()
    await _decide(db, run, version, {"review_state": "approved", "reviewed_by": actor.user_id,
                                     "reviewed_label": actor.name or actor.label, "reviewed_at": now(),
                                     "approved_update": final})
    confirmed = await chains.confirm(db, alarm, run.case_id, verdict, actor.name or actor.label or "", actor, case_alarms,
                                     case_alarms_out)
    queued = await _carry_out(db, alarm, run, final, verdict.get("outcome"), actor.name or actor.label, actor, confirmed)
    await audit.record(db, actor, "investigation.verdict.approved", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=_label(alarm),
                       changes={"run_id": str(run.id), "outcome": verdict.get("outcome"),
                                "confidence": verdict.get("confidence"), "edited": final["edited"],
                                "comment": final["comment"], "sent_to_source": queued,
                                **({"check_issues_acknowledged": len(check.get("issues") or [])} if flagged else {})})
    history.record(db, alarm.tenant_id, alarm.id, "verdict_approved", final["comment"], actor=actor, run_id=str(run.id),
                   outcome=verdict.get("outcome"), edited=final["edited"], sent_to_source=queued)


async def approval_policy(db: AsyncSession, alarm: Alarm) -> dict[str, Any]:
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    return conf.values["approval"]


async def source_accepts_updates(db: AsyncSession, alarm: Alarm) -> bool:
    connector = await db.get(Connector, alarm.connector_id)
    plugin = registry.get(connector.type) if connector else None
    return bool(plugin and (plugin.capabilities.push_comment or plugin.capabilities.push_labels))


async def closes_on_approval(db: AsyncSession, alarm: Alarm) -> str:
    """What an approval closes: `source` (in Nexum and in the source), `nexum`, `off`."""
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    closing = conf.values["guardrails"]["close_on_approval"]
    sends = conf.values["approval"]["source_updates"] != "never" and await source_accepts_updates(db, alarm)
    return "nexum" if closing == "source" and not sends else closing


async def _carry_out(db: AsyncSession, alarm: Alarm, run: AiRun, final: dict[str, Any], outcome: str | None, label: str,
                     actor: Actor | None, confirmed: list[Alarm]) -> bool:
    """What an approved verdict does: queue the update for the source, unless the policy leaves it to the analyst, close
    the alarms it decided (`close_on_approval`; never without an outcome) and those that repeat them, as duplicates.
    `confirmed`: the case alarms this approval confirmed, which get the same update, as those an analyst had put in the
    case. Returns whether the comment goes to the source."""
    policy = await approval_policy(db, alarm)
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    # The case's other alarms are touched only by the verdict of the case.
    to_case = run.case_id is not None and conf.values["correlation"]["apply_verdict_to_case"]
    repeats = conf.values["guardrails"]["close_duplicates"]
    if repeats != "off":
        closed = await duplicates.close_for(db, alarm, label, run_id=run.id, with_case=to_case,
                                            send=repeats == "source" and policy["source_updates"] != "never")
        for alarm_id in closed:
            guardrail_events.record(db, "close_duplicates", tenant_id=alarm.tenant_id, organization_id=alarm.organization_id,
                                    alarm_id=alarm_id, detail=alarm.external_ref)
    decided = await closing.confirmed_open(db, alarm) if to_case else []
    closes = conf.values["guardrails"]["close_on_approval"] if outcome else "off"
    open_now = await db.scalar(select(Alarm.state).where(Alarm.id == alarm.id)) in OPEN_STATES
    sends = policy["source_updates"] != "never" and await source_accepts_updates(db, alarm)
    if policy["source_updates"] != "never":
        await _send(db, alarm, run.id, final, label, decided, {a.id for a in confirmed}, own=sends,
                    outcome=outcome if closes == "source" else None, close_own=open_now)
    if closes != "off" and outcome:
        await closing.close(db, alarm, decided, outcome, label, actor)
    return sends


async def _send(db: AsyncSession, alarm: Alarm, run_id: uuid.UUID, final: dict[str, Any], label: str, decided: list[Alarm],
                confirmed: set[uuid.UUID], *, own: bool, outcome: str | None, close_own: bool) -> None:
    """Queue the source updates of an approval, one per incident: the comment, for the alarm and for those of its case that
    this approval confirmed or that had none (one confirmed before keeps the comment it had), and the closure with
    `outcome`, for all of them."""
    accept = [a for a in decided if await source_accepts_updates(db, a)]
    had_one = await outbox.updated(db, [a.id for a in accept])
    others = [a for a in accept if a.id in confirmed or a.id not in had_one] if own else []
    comment = final["comment"]
    if others:
        head = case_head(await db.scalar(select(Case.number).where(Case.id == alarm.case_id)), [alarm, *others])
        comment = f"{head}\n\n{comment}"
        await db.execute(update(AiRun).where(AiRun.id == run_id).values(approved_update={**final, "head": head}))
    why = f"Verdict approved in Nexum by {label}."
    if own:
        await outbox.add(db, alarm, comment=comment, created_label=label, run_id=run_id,
                         close=why if outcome and close_own else None, outcome=outcome)
    await _propagate_to_case(db, alarm, others, comment, label, run_id, why if outcome else None, outcome)
    if outcome:
        for a in accept:
            if a not in others:
                await outbox.add(db, a, comment=None, created_label=label, run_id=run_id, close=why, outcome=outcome)


def case_head(number: int, alarms: list[Alarm]) -> str:
    """The first line of a comment sent to several incidents: the case and all of them, so that whoever opens one finds
    the others. No words: it is right in every language."""
    return f"**Nexum CASE-{number}** · " + ", ".join(a.external_ref or a.title[:120] for a in alarms)


async def _propagate_to_case(db: AsyncSession, alarm: Alarm, others: list[Alarm], comment: str, label: str,
                             run_id: uuid.UUID, close: str | None, outcome: str | None) -> None:
    """The verdict is the case's: the same comment is queued for each of `others`, with its own outbox item and journal
    entry."""
    for other in others:
        await outbox.add(db, other, comment=comment, created_label=label, run_id=run_id, close=close, outcome=outcome)
        db.add(JournalEntry(tenant_id=other.tenant_id, alarm_id=other.id, author_label="Nexum", type="sync",
                            body=f"Update queued from the verdict approved on {alarm.external_ref or alarm.id} (same case).",
                            details={"event": "case_verdict", "from": alarm.external_ref or str(alarm.id)}))
    if others:
        await audit.record(db, system_actor(), "case.verdict.propagated", tenant_id=alarm.tenant_id, target_type="alarm",
                           target_id=alarm.id, target_label=(alarm.external_ref or "") + " " + alarm.title[:200],
                           changes={"case_id": str(alarm.case_id), "alarms": [str(a.id) for a in others]})


async def _analyst_decides(db: AsyncSession, run_id: uuid.UUID, proposed: str) -> bool:
    """A verdict the policy never approves on its own: the answer to an analyst's request (a follow-up, a rejection),
    one that Nexum started after an analyst rejected the verdict, until an analyst approves one, and one that changes the
    outcome of the verdict the alarm had before, undetermined included."""
    run = await db.get(AiRun, run_id)
    if run is None or (run.question and run.trigger == "manual"):
        return True
    earlier = (standing.of(run.alarm_id, run.case_id), AiRun.id != run.id, AiRun.kind == "investigation",
               AiRun.status == "succeeded", AiRun.created_at <= run.created_at)
    decided = await db.scalar(select(AiRun.review_state).where(*earlier, AiRun.review_state.in_(standing.DECIDED))
                              .order_by(AiRun.created_at.desc()).limit(1))
    if decided == "rejected":
        return True
    outcome = func.coalesce(AiRun.result["verdict"]["outcome"].astext, UNDETERMINED)
    before = await db.scalar(select(outcome).where(*earlier).order_by(AiRun.created_at.desc()).limit(1))
    return before is not None and before != proposed


async def _logs_read(db: AsyncSession, run_id: uuid.UUID) -> bool:
    """Whether a query of the investigation (the run, or an earlier one it continues) returned rows from the source."""
    same = select(AiRun.investigation_id).where(AiRun.id == run_id).scalar_subquery()
    return bool(await db.scalar(select(exists().where(
        InvestigationStep.run_id == AiRun.id, AiRun.investigation_id == same, InvestigationStep.kind == "query",
        InvestigationStep.status == "ok", InvestigationStep.data["row_count"].as_integer() > 0))))


async def _not_grounded(db: AsyncSession, alarm: Alarm, run_id: uuid.UUID, verdict: dict[str, Any]) -> str | None:
    """The guardrail that leaves to an analyst a verdict nothing but the model's word supports: an alarm's own text could
    have talked the model into it."""
    rules = (await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)).values["guardrails"]
    if rules["auto_needs_data"] and not await _logs_read(db, run_id):
        return "auto_needs_data"
    if rules["auto_needs_check"] and (verdict.get("check") or {}).get("judge") not in ("ok", "off"):  # off: a choice
        return "auto_needs_check"
    return None


async def auto_approve(db: AsyncSession, run_id: uuid.UUID, alarm_id: uuid.UUID, verdict: dict[str, Any]) -> bool:
    """At the end of an investigation: approve it on the organization's behalf when its approval policy allows it
    (automatic updates, a benign or false-positive verdict, confidence at the threshold or above, logs read and the check
    done), except where an analyst always decides (`_analyst_decides`). In the caller's transaction, which has just
    stored the run as awaiting approval."""
    alarm = await db.get(Alarm, alarm_id)
    if alarm is None or verdict.get("needs_analyst") or verdict.get("outcome") not in AUTO_OUTCOMES:
        return False
    if alarm.state not in OPEN_STATES and alarm.outcome != verdict["outcome"]:
        return False  # an analyst closed it as something else, while the investigation was going on: their outcome stands
    if (verdict.get("check") or {}).get("status") == "issues":
        return False  # a verdict the check flagged is an analyst's to approve
    if await _analyst_decides(db, run_id, verdict["outcome"]):
        return False
    policy = await approval_policy(db, alarm)
    if policy["source_updates"] != "automatic":
        return False
    # The verdict linked its alarms by now: a rule on any alarm this approval would touch leaves it to the analyst.
    if held := await guardrail_rules.for_analyst(db, alarm, verdict["outcome"]):
        for rule, on in held:
            guardrail_rules.record_on(db, rule, guardrail_rules.ANALYST, on)
        run = await db.get(AiRun, run_id)
        if run is not None and run.result:
            named = {**verdict, "needs_analyst": True, "rules": list(dict.fromkeys(rule.name for rule, _ in held))}
            await db.execute(update(AiRun).where(AiRun.id == run_id, AiRun.review_state == "awaiting").values(
                review_state="needs_analyst", result={**run.result, "verdict": named}))
        return False
    percent = round(verdict["confidence"] * 100)
    if percent < policy["auto_min_confidence"]:
        guardrail_events.record(db, "auto_min_confidence", tenant_id=alarm.tenant_id, organization_id=alarm.organization_id,
                                alarm_id=alarm.id, detail=f"{percent}%")
        return False
    if missing := await _not_grounded(db, alarm, run_id, verdict):
        guardrail_events.record(db, missing, tenant_id=alarm.tenant_id, organization_id=alarm.organization_id,
                                alarm_id=alarm.id)
        return False
    proposed = verdict.get("source_update") or {}
    final = {"comment": (proposed.get("comment") or "").strip(), "edited": False, "automatic": True}
    if not final["comment"]:
        return False
    res = await db.execute(update(AiRun).where(AiRun.id == run_id, AiRun.review_state == "awaiting").values(
        review_state="approved", reviewed_label=POLICY_LABEL, reviewed_at=now(), approved_update=final,
        version=AiRun.version + 1))
    if res.rowcount != 1:
        return False
    run = await db.get(AiRun, run_id)
    confirmed = await chains.confirm(db, alarm, run.case_id, verdict, POLICY_LABEL)
    queued = await _carry_out(db, alarm, run, final, verdict["outcome"], POLICY_LABEL, None, confirmed)
    await audit.record(db, replace(system_actor(), label=POLICY_LABEL), "investigation.verdict.approved",
                       tenant_id=alarm.tenant_id, target_type="alarm", target_id=alarm.id, target_label=_label(alarm),
                       changes={"run_id": str(run_id), "outcome": verdict["outcome"],
                                "confidence": verdict["confidence"], "automatic": True,
                                "threshold": policy["auto_min_confidence"], "comment": final["comment"],
                                "sent_to_source": queued})
    history.record(db, alarm.tenant_id, alarm.id, "verdict_approved", final["comment"], label=POLICY_LABEL,
                   run_id=str(run_id), outcome=verdict["outcome"], automatic=True, edited=False, sent_to_source=queued)
    return True


async def reject(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, run_id: uuid.UUID, version: int,
                 reason: str, investigate_again: bool = False) -> AiRun | None:
    """Reject the verdict with the reason; nothing goes to the source. With `investigate_again`, a new run continues
    the investigation with the reason, which the agent verifies (it is the run's request)."""
    alarm, run = await _latest(db, actor, alarm_id, run_id, to_decide=True)
    reason = reason.strip()[:2000]
    if not reason:
        raise Invalid("investigation_reason_required", "Give the reason for rejecting.")
    await _decide(db, run, version, {"review_state": "rejected", "reviewed_by": actor.user_id,
                                     "reviewed_label": actor.name or actor.label, "reviewed_at": now(),
                                     "review_reason": reason})
    verdict = (run.result or {}).get("verdict") or {}
    await audit.record(db, actor, "investigation.verdict.rejected", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=_label(alarm),
                       changes={"run_id": str(run.id), "outcome": verdict.get("outcome"), "reason": reason,
                                "investigate_again": investigate_again})
    history.record(db, alarm.tenant_id, alarm.id, "verdict_rejected", reason, actor=actor, run_id=str(run.id),
                   outcome=verdict.get("outcome"))
    if not investigate_again:
        return None
    return await runs.request(db, actor, alarm_id, reason, await db.get(Case, run.case_id) if run.case_id else None)


async def _held_step(db: AsyncSession, run: AiRun, seq: int, version: int) -> InvestigationStep:
    """The held query, kept for this transaction: two analysts at once never send it to the source twice."""
    wanted = select(InvestigationStep).where(InvestigationStep.run_id == run.id, InvestigationStep.seq == seq)
    step = await db.scalar(wanted)
    if step is None or step.kind != "query":
        raise NotFound("investigation_step_not_found", "Step not found.")
    step = await db.scalar(wanted.with_for_update(skip_locked=True).execution_options(populate_existing=True))
    if step is None or step.status != "held" or step.version != version:
        raise Conflict("version_conflict", "This query was handled by someone else. Reload and try again.")
    return step


async def _update_step(db: AsyncSession, step: InvestigationStep, version: int, status: str, data: dict) -> None:
    res = await db.execute(update(InvestigationStep).where(InvestigationStep.id == step.id,
                                                           InvestigationStep.version == version,
                                                           InvestigationStep.status == "held")
                           .values(status=status, data=data, version=InvestigationStep.version + 1))
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This query was handled by someone else. Reload and try again.")


async def run_held(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, run_id: uuid.UUID, seq: int, version: int,
                   query: str | None, transport=None) -> InvestigationStep:
    """Run a held query (as proposed, or as edited by the analyst) on the analyst's approval."""
    alarm, run = await _latest(db, actor, alarm_id, run_id)
    step = await _held_step(db, run, seq, version)
    if await db.scalar(select(Connector.enabled).where(Connector.id == alarm.connector_id)) is False:
        raise Invalid(working.SOURCE_OFF, working.SOURCE_OFF_TEXT)  # it stays held, for when the source is on again
    text = (query if query is not None else step.data.get("query") or "").strip()[:8000]
    start = datetime.fromisoformat(step.data["start"])
    end = datetime.fromisoformat(step.data["end"])
    outcome = await run_query(db, actor, alarm, text, start, end, approved=True, transport=transport)
    data = {**step.data, "query": text, "edited": text != step.data.get("query"), "tables": outcome.tables,
            "approved_by": actor.name or actor.label, "approved_at": now().isoformat(),
            "held_reason": step.data.get("reason"), "reason": outcome.reason, "message": outcome.message}
    if outcome.status == "ok" and outcome.result is not None:
        r = outcome.result
        data |= result_data(r.columns, r.rows, r.truncated, r.open_url)
    if outcome.status == "held":  # cannot happen with approved=True; kept as a guard
        raise Conflict("investigation_query_held", "The query is still held.")
    await _update_step(db, step, version, outcome.status, data)
    if outcome.status != "ok":  # one that ran has its record (source_query.py); the analyst's decision has one anyway
        await audit.record(db, actor, "source.query.run", tenant_id=alarm.tenant_id, outcome="failed", target_type="alarm",
                           target_id=alarm.id, target_label=_label(alarm),
                           changes={"tables": outcome.tables, "start": start.isoformat(), "end": end.isoformat(),
                                    "approved": True, "error": outcome.reason})
    history.record(db, alarm.tenant_id, alarm.id, "query_approved", str(step.data.get("purpose") or "")[:2000], actor=actor,
                   run_id=str(run.id), step=seq)
    await db.refresh(step)
    return step


async def dismiss_held(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, run_id: uuid.UUID, seq: int,
                       version: int) -> None:
    alarm, run = await _latest(db, actor, alarm_id, run_id)
    step = await _held_step(db, run, seq, version)
    await _update_step(db, step, version, "dismissed",
                       {**step.data, "dismissed_by": actor.name or actor.label, "dismissed_at": now().isoformat()})
    await audit.record(db, actor, "investigation.query.dismissed", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=_label(alarm),
                       changes={"run_id": str(run.id), "step": seq, "reason": step.data.get("reason"),
                                "tables": step.data.get("tables")})
    history.record(db, alarm.tenant_id, alarm.id, "query_dismissed", str(step.data.get("purpose") or "")[:2000], actor=actor,
                   run_id=str(run.id), step=seq)


async def follow_up(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, request: str) -> AiRun:
    """A new investigation run that continues the earlier ones with the analyst's request: those of the alarm, as its page
    shows them; those of the case it is in when it has none of its own."""
    request = request.strip()[:4000]
    if not request:
        raise Invalid("investigation_request_required", "Write what the agent should look into.")
    alarm = await get_alarm(db, actor, alarm_id)
    case = await db.get(Case, alarm.case_id) if alarm.case_id is not None else None
    if case is not None:
        of_case = await db.scalar(select(AiRun.id).where(AiRun.alarm_id == alarm_id, AiRun.case_id == case.id,
                                                         AiRun.kind == "investigation").limit(1))
        if of_case is None or await standing.latest(db, alarm_id) is not None:
            case = None
    return await runs.request(db, actor, alarm_id, request, case)


# --- Review queue -------------------------------------------------------------------------------------------

@dataclass
class QueueItem:
    alarm: Alarm
    organization: str
    run: AiRun
    triage: dict[str, Any] | None  # the first-stage classification, as soon as the run has it


def _latest_runs() -> Any:
    """The run that stands for each case and for each alarm alone."""
    one = func.coalesce(AiRun.case_id, AiRun.alarm_id)
    return (select(AiRun).where(AiRun.kind == "investigation", standing.counts()).ext(distinct_on(one))
            .order_by(one, AiRun.created_at.desc()).subquery())


def _view(q: Select, latest: Any, view: str) -> Select:
    if view in OPEN_REVIEW:
        return q.where(latest.c.review_state == view, Alarm.state != "closed")
    if view == "running":
        return q.where(latest.c.status.in_(("queued", "running")))
    if view == "approved_today":
        return q.where(latest.c.review_state == "approved",
                       latest.c.reviewed_at >= now().replace(hour=0, minute=0, second=0, microsecond=0))
    return q


async def queue(db: AsyncSession, actor: Actor, view: str, limit: int = 200) -> list[QueueItem]:
    if view not in VIEWS:
        raise Invalid("invalid_view", "Unknown view.", field="view")
    latest = _latest_runs()
    q = scoped(actor, select(Alarm, Organization.name, latest.c.id)
               .join(latest, latest.c.alarm_id == Alarm.id)
               .join(Organization, Organization.id == Alarm.organization_id))
    rows = (await db.execute(_view(q, latest, view).order_by(latest.c.created_at.desc()).limit(limit))).all()
    ids = [x[2] for x in rows]
    by_id = {r.id: r for r in (await db.scalars(select(AiRun).where(AiRun.id.in_(ids)))).all()}
    triage: dict[uuid.UUID, dict[str, Any]] = {}  # the latest classification of each alarm (follow-ups have none)
    for t in (await db.scalars(select(InvestigationStep).where(
            InvestigationStep.alarm_id.in_([a.id for a, _, _ in rows]), InvestigationStep.kind == "triage")
            .order_by(InvestigationStep.created_at))).all():
        triage[t.alarm_id] = t.data
    return [QueueItem(alarm=a, organization=org, run=by_id[rid], triage=triage.get(a.id)) for a, org, rid in rows]


async def counts(db: AsyncSession, actor: Actor) -> dict[str, int]:
    latest = _latest_runs()
    out: dict[str, int] = {}
    for view in VIEWS:
        q = scoped(actor, select(func.count()).select_from(Alarm).join(latest, latest.c.alarm_id == Alarm.id))
        out[view] = await db.scalar(_view(q, latest, view)) or 0
    return out


async def stop(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, run_id: uuid.UUID) -> str:
    """Stop the alarm's investigation in progress. A queued run ends here; a running one is cancelled by its
    worker within seconds (app.ai.run_control). Returns the run's state when asked: queued | running."""
    alarm, run = await _latest(db, actor, alarm_id, run_id)
    by = actor.name or actor.label
    ended = await db.execute(update(AiRun).where(AiRun.id == run.id, AiRun.status == "queued").values(
        status="failed", error_code="stopped", error_message=by[:500], finished_at=now(), review_state=None))
    state = "queued" if ended.rowcount == 1 else await db.scalar(select(AiRun.status).where(AiRun.id == run.id))
    if state not in ("queued", "running"):
        raise Conflict("investigation_not_running", "This investigation is no longer in progress.")
    if state == "running":
        await run_control.request_stop(run.id, by)
    for analysis in await analyses.stop(db, run.id, by):  # those of the case's other alarms it waited for
        await run_control.request_stop(analysis, by)
    await audit.record(db, actor, "investigation.stopped", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=_label(alarm), changes={"run_id": str(run.id), "state": state})
    history.record(db, alarm.tenant_id, alarm.id, "investigation_stopped", actor=actor, run_id=str(run.id))
    return state

