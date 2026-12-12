"""The AI analysis of one alarm (docs/DESIGN.md, *Analysis engine*).

Modes:
- mentis: Mentis conducts the analysis (POST /assist/triage) with the organization's knowledge base;
- llm: a language model conducts it with Nexum's tools, without organization knowledge;
- hybrid: the language model conducts it and consults Mentis (tool `organization_context`).

The result is a proposal shown in the alarm's Analysis tab; state and outcome never change without an
analyst. Every request to a model or to Mentis is recorded in ai_requests.
"""

import asyncio
import contextlib
import json
import uuid
from collections.abc import Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select, update

from app.ai import language, llm, mentis, run_control
from app.ai import settings as ai_settings
from app.ai.providers import ProviderAccess, access
from app.core.db import session_scope
from app.core.logging import bind_context, emit, emit_error
from app.models import AiRequest, AiRun, Alarm, AlarmEntity, JournalEntry, Organization, Tenant, User

OUTCOMES = ["true_positive_malicious", "true_positive_authorized", "benign", "false_positive", "duplicate"]
RELATED_DAYS = 30
RELATED_LIMIT = 10


class AnalysisFailed(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def now() -> datetime:
    return datetime.now(UTC)


SUBMIT_TOOL = {
    "name": "submit_analysis",
    "description": "Submit the final analysis of the alarm. Call it exactly once, when the investigation is done.",
    "parameters": {
        "type": "object",
        "properties": {
            "hypothesis": {"type": "string", "description": "What most likely happened, in 2-4 sentences."},
            "evidence": {"type": "array", "items": {"type": "object", "properties": {
                "finding": {"type": "string"},
                "source": {"type": "string", "description": "alarm, related_alarms, organization_context"}},
                "required": ["finding"]}},
            "impact": {"type": "string"},
            "recommendations": {"type": "string", "description": "Next steps for the analyst: checks, containment."},
            "proposed_outcome": {"type": "string", "enum": OUTCOMES},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["hypothesis", "evidence", "recommendations", "proposed_outcome", "confidence"],
    },
}
RELATED_TOOL = {
    "name": "related_alarms",
    "description": "Other alarms of the same organization in the last 30 days that share a value (user, host, IP, domain, hash).",
    "parameters": {"type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"]},
}
CONTEXT_TOOL = {
    "name": "organization_context",
    "description": ("Search the organization's own knowledge (operating procedures, playbooks, asset inventory, "
                    "past tickets) in Mentis. Ask a precise question."),
    "parameters": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]},
}

ANSWER_TOOL = {
    "name": "submit_answer",
    "description": "Give your answer to the analyst's question. Call it exactly once, when you are done.",
    "parameters": {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]},
}
HISTORY_TURNS = 10

LANG = {"it": "Italian", "en": "English"}


def _system_prompt(language: str, organization: str, hybrid: bool, single_pass: bool) -> str:
    tools = "related_alarms" + (", organization_context" if hybrid else "")
    how = ("Answer with one JSON object with the fields of submit_analysis." if single_pass else
           f"Investigate with the tools ({tools}), then call submit_analysis once.")
    return (
        "You are a senior SOC analyst assisting a colleague at a managed security service provider. "
        f"You triage one alarm of the organization '{organization}'. Reason as an incident responder: map the "
        "activity to MITRE ATT&CK, form a hypothesis, look for corroborating or contradicting evidence, and "
        "say what the analyst should verify or contain. Base every finding on the data you were given or on tool "
        "results; never invent log content. "
        f"{how} Your result is a proposal: the analyst decides. Write in {LANG.get(language, 'English')}."
    )


def _question_prompt(language: str, organization: str, hybrid: bool) -> str:
    tools = "related_alarms" + (", organization_context" if hybrid else "")
    return (
        "You are a senior SOC analyst at a managed security service provider, assisting a colleague who is working "
        f"one alarm of the organization '{organization}'. Answer their questions about it precisely and briefly. "
        f"Use the tools ({tools}) when they help; base every statement on the alarm data, the earlier analysis or "
        "tool results, and say when something cannot be determined from them; never invent log content. "
        f"Then call submit_answer once. Write in {LANG.get(language, 'English')}."
    )


def _alarm_context(alarm: Alarm, entities: list[AlarmEntity], raw_logs: bool) -> dict[str, Any]:
    ctx: dict[str, Any] = {
        "title": alarm.title, "description": alarm.description, "severity": alarm.severity,
        "source": alarm.source_type, "source_severity": alarm.source_severity, "source_status": alarm.source_status,
        "rule": alarm.rule_name, "products": alarm.products, "mitre_tactics": alarm.mitre_tactics,
        "mitre_techniques": alarm.mitre_techniques,
        "first_event_at": alarm.first_event_at.isoformat() if alarm.first_event_at else None,
        "last_event_at": alarm.last_event_at.isoformat() if alarm.last_event_at else None,
        "entities": [{"type": e.type, "value": e.value} for e in entities],
    }
    if raw_logs and alarm.raw:
        ctx["raw"] = json.dumps(alarm.raw, default=str)[:20000]
    return ctx


class Runner:
    def __init__(self, run: AiRun, transport: httpx.AsyncBaseTransport | None = None):
        self.run = run
        self.transport = transport
        self.steps: list[dict[str, Any]] = []
        self.input_tokens = 0
        self.cached_tokens = 0  # of input_tokens, read from the provider's prompt cache
        self.output_tokens = 0
        self.mentis_wait_s = mentis.DEFAULT_WAIT_S

    async def log(self, service: str, purpose: str, *, provider: ProviderAccess | None = None, model: str | None = None,
                  tokens: tuple[int, int] = (0, 0), ms: int = 0, outcome: str = "succeeded",
                  error_code: str | None = None) -> None:
        async with session_scope("tenant", self.run.tenant_id) as db:
            db.add(AiRequest(tenant_id=self.run.tenant_id, organization_id=self.run.organization_id, run_id=self.run.id,
                             service=service, provider_id=provider.id if provider else None,
                             model=model or (provider.model if provider else None), purpose=purpose,
                             input_tokens=tokens[0], output_tokens=tokens[1], duration_ms=ms, outcome=outcome,
                             error_code=error_code))
            await db.commit()

    async def related(self, alarm: Alarm, value: str) -> list[dict[str, Any]]:
        since = now() - timedelta(days=RELATED_DAYS)
        async with session_scope("tenant", alarm.tenant_id) as db:
            rows = (await db.execute(
                select(Alarm.external_ref, Alarm.title, Alarm.severity, Alarm.state, Alarm.outcome, Alarm.created_at,
                       AlarmEntity.type)
                .join(AlarmEntity, AlarmEntity.alarm_id == Alarm.id)
                .where(Alarm.tenant_id == alarm.tenant_id, Alarm.organization_id == alarm.organization_id,
                       Alarm.id != alarm.id, Alarm.created_at >= since,
                       func.lower(AlarmEntity.value) == value.strip().lower())
                .order_by(Alarm.created_at.desc()).limit(RELATED_LIMIT))).all()
        return [{"reference": r[0], "title": r[1], "severity": r[2], "state": r[3], "outcome": r[4],
                 "created_at": r[5].isoformat(), "matched_as": r[6]} for r in rows]

    async def check_limits(self, limits: dict[str, int]) -> None:
        async with session_scope("tenant", self.run.tenant_id) as db:
            hour = await db.scalar(select(func.count()).select_from(AiRun).where(
                AiRun.tenant_id == self.run.tenant_id, AiRun.id != self.run.id,
                AiRun.created_at >= now() - timedelta(hours=1), AiRun.status != "queued"))
            day_start = now().replace(hour=0, minute=0, second=0, microsecond=0)
            tokens = await db.scalar(select(func.coalesce(func.sum(AiRequest.input_tokens + AiRequest.output_tokens), 0))
                                     .where(AiRequest.tenant_id == self.run.tenant_id, AiRequest.created_at >= day_start))
        if hour >= limits["analyses_per_hour"]:
            raise AnalysisFailed("ai_limit_hourly", "Hourly analysis limit reached.")
        if tokens >= limits["tokens_per_day"]:
            raise AnalysisFailed("ai_limit_tokens", "Daily token limit reached.")

    async def execute(self) -> dict[str, Any]:
        run = self.run
        async with session_scope("tenant", run.tenant_id) as db:
            alarm = await db.get(Alarm, run.alarm_id)
            entities = list((await db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id == run.alarm_id))).all())
            org = await db.get(Organization, run.organization_id)
            earlier = list((await db.scalars(
                select(AiRun).where(AiRun.alarm_id == run.alarm_id, AiRun.id != run.id, AiRun.status == "succeeded",
                                    AiRun.created_at <= run.created_at)
                .order_by(AiRun.created_at.desc()).limit(HISTORY_TURNS))).all())[::-1]
            conf = await ai_settings.resolve(db, run.tenant_id, run.organization_id)
            provider = await access(db, run.tenant_id, conf.values["provider"]["provider_id"])
        async with session_scope("platform") as pdb:
            tenant = await pdb.get(Tenant, run.tenant_id)
        if alarm is None or org is None:
            raise AnalysisFailed("alarm_not_found", "The alarm no longer exists.")
        await self.check_limits(conf.values["limits"])

        data = conf.values["data"]
        mode = run.mode
        mentis_url = conf.values["mentis"]["url"]
        self.mentis_wait_s = conf.values["mentis"]["answer_minutes"] * 60.0
        kb = conf.values["knowledge_base"]["customer_id"]
        notes: list[str] = list(conf.notes)
        if data["exclude_llm"] and mode != "mentis":
            if not mentis_url:
                raise AnalysisFailed("organization_excluded", "This organization is excluded from the language model "
                                     "and Mentis is not configured.")
            mode, notes = "mentis", [*notes, "excluded_from_llm"]
        if mode == "hybrid" and not (mentis_url and kb):
            mode, notes = "llm", [*notes, "mentis_not_configured" if not mentis_url else "no_knowledge_base"]
        context = _alarm_context(alarm, entities, data["raw_logs"])
        language = await self.language(tenant)

        if run.kind == "question":
            return await self._answer(run.question or "", mode, context, language, org.name, earlier, provider,
                                      mentis_url, conf.mentis_key, kb, alarm, notes)

        if mode == "mentis":
            if not mentis_url:
                raise AnalysisFailed("mentis_not_configured", "Mentis is not configured.")
            if not kb:  # a setting to fix, not a Mentis failure: no request is made or counted
                raise AnalysisFailed("mentis_no_knowledge_base", "The organization has no Mentis customer mapped.")
            question = _mentis_triage_question(context, language)
            try:
                answer, ms = await mentis.ask(mentis_url, conf.mentis_key, kb, question, self.transport, self.mentis_wait_s)
            except llm.LlmError as exc:
                await self.log("mentis", "triage", outcome="failed", error_code=exc.code)
                raise AnalysisFailed(exc.code, str(exc)) from exc
            await self.log("mentis", "triage", ms=ms)
            return {"hypothesis": answer["content"][:8000], "impact": None, "recommendations": "",
                    "evidence": [{"finding": _cite(c), "source": "mentis"} for c in answer["citations"]][:20],
                    "proposed_outcome": None, "confidence": None, "mode": "mentis",
                    "notes": [*notes, *(["mentis_not_found"] if answer["status"] != "ok" else [])],
                    "steps": [{"tool": "mentis_triage", "summary": answer["status"]}]}

        if provider is None:
            raise AnalysisFailed("no_provider", "No language model is configured for this organization.")
        hybrid = mode == "hybrid"
        tools = [RELATED_TOOL, *([CONTEXT_TOOL] if hybrid else []), SUBMIT_TOOL]
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": _system_prompt(language, org.name, hybrid, False)},
            {"role": "user", "content": "Alarm to triage:\n" + json.dumps(context, ensure_ascii=False, indent=1)},
        ]
        iterations = conf.values["automatic"]["max_iterations"]
        for i in range(iterations):
            last = i == iterations - 1
            reply = await self._chat(provider, messages, [SUBMIT_TOOL] if last else tools,
                                     force="submit_analysis" if last else None)
            if not reply.tool_calls:
                parsed = _parse_json(reply.text)
                if parsed is not None:
                    return {**_normalize(parsed), "mode": mode, "notes": [*notes, "single_pass"],
                            "steps": self.steps}
                messages += [{"role": "assistant", "content": reply.text or ""},
                             {"role": "user", "content": "Call submit_analysis with your result."}]
                continue
            messages.append({"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls})
            for call in reply.tool_calls:
                if call["name"] == "submit_analysis":
                    return {**_normalize(call["arguments"]), "mode": mode, "notes": notes, "steps": self.steps}
                output = await self._tool(call, alarm, mentis_url, conf.mentis_key, kb)
                messages.append({"role": "tool", "tool_call_id": call["id"], "name": call["name"],
                                 "content": json.dumps(output, ensure_ascii=False)[:12000]})
        raise AnalysisFailed("no_result", "The model did not submit an analysis within the iteration limit.")

    async def _answer(self, question: str, mode: str, context: dict[str, Any], language: str, organization: str,
                      earlier: list[AiRun], provider: ProviderAccess | None, mentis_url: str | None,
                      mentis_key: str | None, kb: str | None, alarm: Alarm, notes: list[str]) -> dict[str, Any]:
        """An analyst's question in the alarm's assistant, answered with the alarm, the conversation so far and
        the same tools as the analysis."""
        if mode == "mentis":
            if not mentis_url:
                raise AnalysisFailed("mentis_not_configured", "Mentis is not configured.")
            if not kb:
                raise AnalysisFailed("mentis_no_knowledge_base", "The organization has no Mentis customer mapped.")
            ask = (f"{question}\n\nAnswer in {LANG.get(language, 'English')} about this security alarm:\n"
                   + json.dumps(context, ensure_ascii=False, indent=1))
            try:
                answer, ms = await mentis.ask(mentis_url, mentis_key, kb, ask, self.transport, self.mentis_wait_s)
            except llm.LlmError as exc:
                await self.log("mentis", "question", outcome="failed", error_code=exc.code)
                raise AnalysisFailed(exc.code, str(exc)) from exc
            await self.log("mentis", "question", ms=ms)
            return {"answer": answer["content"][:8000], "sources": [_cite(c) for c in answer["citations"]][:20],
                    "mode": "mentis", "notes": notes, "steps": [{"tool": "mentis_question", "summary": answer["status"]}]}
        if provider is None:
            raise AnalysisFailed("no_provider", "No language model is configured for this organization.")
        hybrid = mode == "hybrid"
        tools = [RELATED_TOOL, *([CONTEXT_TOOL] if hybrid else []), ANSWER_TOOL]
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": _question_prompt(language, organization, hybrid)},
            {"role": "user", "content": "The alarm:\n" + json.dumps(context, ensure_ascii=False, indent=1)},
            {"role": "assistant", "content": "Understood. What is your question?"},
        ]
        for prev in earlier:
            res = prev.result or {}
            if prev.kind == "question":
                messages += [{"role": "user", "content": prev.question or ""},
                             {"role": "assistant", "content": str(res.get("answer") or "")[:4000]}]
            else:
                messages += [{"role": "user", "content": "Analyse the alarm."},
                             {"role": "assistant", "content": json.dumps(
                                 {k: res.get(k) for k in ("hypothesis", "evidence", "impact", "recommendations",
                                                          "proposed_outcome", "confidence")}, ensure_ascii=False)[:6000]}]
        messages.append({"role": "user", "content": question})
        iterations = 6
        for i in range(iterations):
            last = i == iterations - 1
            reply = await self._chat(provider, messages, [ANSWER_TOOL] if last else tools,
                                     force="submit_answer" if last else None)
            if not reply.tool_calls:
                if reply.text:
                    return {"answer": reply.text[:8000], "mode": mode, "notes": notes, "steps": self.steps}
                messages.append({"role": "user", "content": "Call submit_answer with your answer."})
                continue
            messages.append({"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls})
            for call in reply.tool_calls:
                if call["name"] == "submit_answer":
                    answer = str((call["arguments"] or {}).get("answer") or "")[:8000]
                    return {"answer": answer, "mode": mode, "notes": notes, "steps": self.steps}
                output = await self._tool(call, alarm, mentis_url, mentis_key, kb)
                messages.append({"role": "tool", "tool_call_id": call["id"], "name": call["name"],
                                 "content": json.dumps(output, ensure_ascii=False)[:12000]})
        raise AnalysisFailed("no_result", "The model did not answer within the iteration limit.")

    async def language(self, tenant: Tenant | None) -> str:
        """The language the run writes in (and asks Mentis in), as in Mentis: what the analyst wrote decides (a
        question, a follow-up request: Italian text gets an Italian answer whatever the profile); a text too short
        to tell is read with the analyst's earlier requests on the alarm. Without text (an investigation started
        with the button, an automatic run): the analyst's own language, else the tenant's default. The prompts stay
        in English; the model is told which language to write in."""
        own = None
        async with session_scope("tenant", self.run.tenant_id) as db:
            if self.run.requested_by:
                own = await db.scalar(select(User.language).where(User.id == self.run.requested_by))
            earlier: list[str] = []
            if self.run.question and self.run.requested_by:
                earlier = [q for q in (await db.scalars(
                    select(AiRun.question).where(AiRun.alarm_id == self.run.alarm_id,
                                                 AiRun.requested_by == self.run.requested_by,
                                                 AiRun.id != self.run.id, AiRun.question.is_not(None))
                    .order_by(AiRun.created_at.desc()).limit(4))).all() if q]
        if self.run.question:
            written = await asyncio.to_thread(language.of_question, self.run.question, earlier[::-1])
            if written in LANG:
                return written
        if own in LANG:
            return own
        return tenant.default_language if tenant else "en"

    async def _chat(self, provider: ProviderAccess, messages, tools, force: str | None = None,
                    max_tokens: int = 2000) -> llm.Reply:
        await run_control.set_activity(self.run.id, "model", provider.name)
        try:
            reply = await llm.chat(provider, messages, tools, force=force, max_tokens=max_tokens,
                                   transport=self.transport)
        except llm.LlmError as exc:
            await self.log("llm", "analysis", provider=provider, outcome="failed", error_code=exc.code)
            raise AnalysisFailed(exc.code, str(exc)) from exc
        self.input_tokens += reply.input_tokens
        self.output_tokens += reply.output_tokens
        self.cached_tokens += reply.cached_tokens
        await self.log("llm", "analysis", provider=provider, tokens=(reply.input_tokens, reply.output_tokens),
                       ms=reply.duration_ms)
        return reply

    async def _tool(self, call: dict[str, Any], alarm: Alarm, mentis_url: str | None,
                    mentis_key: str | None, kb: str | None) -> Any:
        args = call["arguments"] or {}
        if call["name"] == "related_alarms":
            value = str(args.get("value", ""))
            found = await self.related(alarm, value) if value else []
            self.steps.append({"tool": "related_alarms", "summary": f"{value}: {len(found)}"})
            return found
        if call["name"] == "organization_context" and mentis_url:
            question = str(args.get("question", ""))[:1000]
            await run_control.set_activity(self.run.id, "mentis")
            try:
                answer, ms = await mentis.ask(mentis_url, mentis_key, kb, question, self.transport, self.mentis_wait_s)
            except llm.LlmError as exc:
                await self.log("mentis", "context", outcome="failed", error_code=exc.code)
                self.steps.append({"tool": "organization_context", "summary": exc.code})
                return {"error": exc.code}
            await self.log("mentis", "context", ms=ms)
            self.steps.append({"tool": "organization_context",
                               "summary": f"{question[:200]} ({len(answer['citations'])})"})
            return {"status": answer["status"], "answer": answer["content"][:6000],
                    "sources": [_cite(c) for c in answer["citations"]]}
        return {"error": "unknown_tool"}


def _cite(c: dict[str, Any]) -> str:
    where = ", ".join(str(x) for x in (c.get("heading"), f"p. {c['page']}" if c.get("page") else None) if x)
    return f"[{c.get('n')}] {c.get('document') or ''}{f' ({where})' if where else ''}".strip()


def _mentis_triage_question(context: dict[str, Any], language: str) -> str:
    lang = LANG.get(language, "English")
    return (f"Triage this security alarm for our SOC, in {lang}. Using our procedures, asset inventory and past "
            "tickets: what is it likely to be, who or what is involved, what our procedure says to verify and to do, "
            "and whom to escalate to.\n\n" + json.dumps(context, ensure_ascii=False, indent=1))


def _parse_json(text: str | None) -> dict[str, Any] | None:
    if not text:
        return None
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return data if isinstance(data, dict) and "hypothesis" in data else None


def _normalize(r: dict[str, Any]) -> dict[str, Any]:
    evidence = r.get("evidence") or []
    if isinstance(evidence, str):
        evidence = [{"finding": evidence}]
    outcome = r.get("proposed_outcome")
    try:
        confidence: float | None = max(0.0, min(1.0, float(r["confidence"])))
    except (KeyError, TypeError, ValueError):
        confidence = None
    return {
        "hypothesis": str(r.get("hypothesis") or "")[:4000],
        "evidence": [{"finding": str(e.get("finding", ""))[:1000], "source": str(e.get("source") or "")[:60]}
                     for e in evidence if isinstance(e, dict)][:20],
        "impact": str(r.get("impact") or "")[:2000] or None,
        "recommendations": str(r.get("recommendations") or "")[:4000],
        "proposed_outcome": outcome if outcome in OUTCOMES else None,
        "confidence": round(confidence, 2) if confidence is not None else None,
    }


async def run_analysis(run_id: uuid.UUID, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """Run one queued analysis (worker). Returns the final status. Safe to call twice: a run is taken once."""
    async with session_scope("platform") as pdb:
        run = await pdb.get(AiRun, run_id)
        if run is None:
            return "missing"
        taken = await pdb.execute(update(AiRun).where(AiRun.id == run_id, AiRun.status == "queued")
                                  .values(status="running", started_at=now()))
        await pdb.commit()
        if taken.rowcount != 1:
            return run.status
    bind_context(tenant_id=run.tenant_id, alarm_id=run.alarm_id, run_id=run.id)
    if run.kind == "investigation":
        from app.investigation.agent import InvestigationRunner  # the agent builds on this module
        runner: Runner = InvestigationRunner(run, transport)
    else:
        runner = Runner(run, transport)
    values: dict[str, Any]
    try:
        result = await _until_stopped(run.id, runner.execute())
        values = {"status": "succeeded", "result": result}
        outcome = (result.get("verdict") or {}).get("outcome") if run.kind == "investigation" \
            else result.get("proposed_outcome")
        emit("ai.analysis.completed", kind=run.kind, mode=result["mode"], outcome=outcome,
             input_tokens=runner.input_tokens, output_tokens=runner.output_tokens, cached_tokens=runner.cached_tokens)
    except AnalysisFailed as exc:
        values = {"status": "failed", "error_code": exc.code, "error_message": str(exc)[:500],
                  "result": {"steps": runner.steps} if runner.steps else None}
        emit("ai.analysis.failed", kind=run.kind, error_code=exc.code)
    except Exception as exc:  # noqa: BLE001 - a run must end in a final state
        values = {"status": "failed", "error_code": "internal_error", "error_message": type(exc).__name__}
        emit("ai.analysis.failed", error_code="internal_error", error_type=type(exc).__name__)
    await run_control.clear(run.id)
    if run.kind == "investigation":  # what the review queue shows: a verdict to approve, or work for an analyst
        verdict = (values.get("result") or {}).get("verdict") if values["status"] == "succeeded" else None
        values["review_state"] = "awaiting" if verdict and not verdict["needs_analyst"] else \
            None if values.get("error_code") == "stopped" else "needs_analyst"  # stopped: the analyst knows
    async with session_scope("tenant", run.tenant_id) as db:
        await db.execute(update(AiRun).where(AiRun.id == run.id).values(
            **values, finished_at=now(), input_tokens=runner.input_tokens, output_tokens=runner.output_tokens))
        await run_control.end_running_steps(db, run.id, values.get("error_code") or "interrupted")
        if values["status"] == "succeeded" and run.kind == "investigation":
            await _chain(db, run.alarm_id, values["result"]["verdict"])
        if values.get("review_state") == "awaiting":
            from app.investigation.review import auto_approve  # the investigation builds on this module
            await auto_approve(db, run.id, run.alarm_id, values["result"]["verdict"])
        if run.kind == "question":  # a conversation in the assistant, not a fact of the case
            await db.commit()
            return values["status"]
        result = values.get("result") or {}
        if values["status"] == "succeeded" and run.kind == "investigation":
            from app.investigation.agent import journal_text as verdict_text
            verdict = result["verdict"]
            body = verdict_text(result)
            details = {"event": "ai_investigation", "run_id": str(run.id), "outcome": verdict["outcome"],
                       "confidence": verdict["confidence"], "mode": result["mode"]}
        elif values["status"] == "succeeded":
            body = journal_text(result)
            details = {"event": "ai_analysis", "run_id": str(run.id), "outcome": result["proposed_outcome"],
                       "confidence": result["confidence"], "mode": result["mode"]}
        else:
            body = values.get("error_message") or ""
            details = {"event": "ai_analysis_failed", "run_id": str(run.id), "error_code": values["error_code"]}
        db.add(JournalEntry(tenant_id=run.tenant_id, alarm_id=run.alarm_id, author_label="AI", type="mentis",
                            body=body, details=details, organization_visible=False))
        await db.commit()
    return values["status"]


async def _chain(db, alarm_id: uuid.UUID, verdict: dict[str, Any]) -> None:
    """The verdict's chain into a case, in a savepoint: a failure is logged and never loses the verdict."""
    if not (verdict.get("chain") or {}).get("alarms"):
        return
    from app.cases import chains  # cases build on the investigation's results
    try:
        async with db.begin_nested():
            await chains.apply(db, alarm_id, verdict)
    except Exception as exc:  # noqa: BLE001 - the verdict is stored anyway; the case can be formed by an analyst
        emit_error("case.chain.failed", exc)


STOP_POLL_S = 2.0


async def _until_stopped(run_id: uuid.UUID, work: Coroutine[Any, Any, dict[str, Any]]) -> dict[str, Any]:
    """Run the work, cancelled as soon as an analyst asks to stop the run (a model call or a wait on Mentis in
    flight ends at once), renewing the run's lease meanwhile (app.ai.run_control). A stop ends in
    AnalysisFailed('stopped', who asked)."""
    task = asyncio.ensure_future(work)
    try:
        while True:
            await run_control.renew(run_id)
            done, _ = await asyncio.wait({task}, timeout=STOP_POLL_S)
            if done:
                return task.result()
            by = await run_control.stop_requested(run_id)
            if by:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
                raise AnalysisFailed("stopped", by)
    finally:
        if not task.done():
            task.cancel()


def journal_text(r: dict[str, Any]) -> str:
    """An analysis as it is written in the journal: the hypothesis, then evidence, impact and next steps."""
    parts = [r.get("hypothesis") or ""]
    if r.get("evidence"):
        parts.append("\n".join(f"- {e['finding']}" for e in r["evidence"] if e.get("finding")))
    for key in ("impact", "recommendations"):
        if r.get(key):
            parts.append(str(r[key]))
    return "\n\n".join(p for p in parts if p)[:20000]
