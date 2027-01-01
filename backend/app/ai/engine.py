"""Running an AI investigation of one alarm (docs/DESIGN.md, *Investigation*): the shared machinery of the agent in
app.investigation.agent — taking a queued run, its limits, the model and its tools, the requests recorded in
ai_requests, a stop asked by an analyst, and what the run leaves behind (journal, review, chain).

The result is a proposal; state and outcome never change without an analyst (or the approval rules)."""

import asyncio
import contextlib
import json
import time
import uuid
from collections.abc import Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import and_, exists, func, select, update

from app.ai import adapt, language, llm, mentis, run_control, standing, usage
from app.ai.providers import ProviderAccess
from app.cases.keys import written_as
from app.cases.locks import lock_with_case
from app.core.db import session_scope
from app.core.logging import bind_context, emit, emit_error
from app.guardrails import events as guardrail_events
from app.models import AiRequest, AiRun, Alarm, AlarmEntity, Case, Tenant, User
from app.services import history
from app.services.timespan import position

RELATED_LIMIT = 10


# How long an investigation nobody asked for waits for room within the usage limits, from its request; then it ends as
# not done, for an analyst to look at.
LIMIT_WAIT = timedelta(hours=24)
LIMIT_RETRY = timedelta(minutes=15)  # at most, before it is looked at again: a limit can be raised meanwhile


class AnalysisFailed(Exception):
    """`until`: of a usage limit, when there is room again."""

    def __init__(self, code: str, message: str, until: datetime | None = None):
        super().__init__(message)
        self.code = code
        self.until = until


def now() -> datetime:
    return datetime.now(UTC)


LANG = {"it": "Italian", "en": "English"}
# The model's context window (the provider's setting): a turn is kept within CONTEXT_USE of it, its reply included;
# a reply takes at most a quarter of it. Tokens are estimated from the text (about 3 characters each, on the safe
# side for JSON and Italian) until the model has answered once; from then on the estimate is corrected by what the
# model reported it read (its tokenizer), within SCALE_LIMITS: a server that cuts the conversation reports less
# than it was sent, and that is caught by _check_server_window, not taken as the model's tokenizer.
CONTEXT_USE = 0.9
CHARS_PER_TOKEN = 3
SCALE_LIMITS = (0.5, 2.0)
# 5xx, a proxy's error, a dropped connection, a model that stays silent: the same turn is asked again, waiting longer
# each time (5 s, 15 s, 45 s), before the run is given up. After a silence the next one may last longer (`llm.SILENCE_S`):
# a model still reading a long conversation must not be cut at the same point every time.
RETRYABLE = {"llm_unavailable", "llm_unreachable", "llm_timeout"}
MODEL_ATTEMPTS = 4
RETRY_AFTER_S = 5.0
# Too many requests or tokens a minute: waited out, as long as the provider asks (at most RATE_WAIT_MAX_S) or longer at
# each attempt.
RATE_ATTEMPTS = 4
RATE_WAIT_S = 15.0
RATE_WAIT_MAX_S = 60.0
KEEP_RECENT = 2
# A server cutting the conversation: the tokens read grow by less than 2% while the conversation grows by at least
# 1,500 tokens (several turns), for any provider that reports its usage.
PLATEAU = 1.02
PLATEAU_GROWTH = 1500
OWN_CONVERSATION = ("check", "classification")  # purposes of a request that is not a turn of the investigation
MIN_SERVER_WINDOW = 1000  # the latest tool results are never shortened


def _alarm_context(alarm: Alarm, entities: list[AlarmEntity], raw: dict[str, Any] | None) -> dict[str, Any]:
    """`raw`: the original event, when the settings let the model see it."""
    ctx: dict[str, Any] = {
        "incident": alarm.external_ref, "title": alarm.title, "description": alarm.description, "severity": alarm.severity,
        "source": alarm.source_type, "source_severity": alarm.source_severity, "source_status": alarm.source_status,
        "rule": alarm.rule_name, "products": alarm.products, "mitre_tactics": alarm.mitre_tactics,
        "mitre_techniques": alarm.mitre_techniques,
        "first_event_at": alarm.first_event_at.isoformat() if alarm.first_event_at else None,
        "last_event_at": alarm.last_event_at.isoformat() if alarm.last_event_at else None,
        "entities": [{"type": e.type, "value": e.value} for e in entities],
    }
    if raw:
        ctx["raw"] = json.dumps(raw, default=str)[:20000]
    return ctx


class Runner:
    def __init__(self, run: AiRun, transport: httpx.AsyncBaseTransport | None = None):
        self.run = run
        self.interventions: set[str] = set()  # the guardrails that intervened in this run
        self.related_days = 30  # the organization's setting, once read
        self.transport = transport
        self.steps: list[dict[str, Any]] = []
        self.context_shortened: set[int] = set()  # steps whose results the model now sees shortened
        self.context_cut = False  # the model's server likely cut the conversation
        self.context_window = 0
        self._scale: dict[Any, float] = {}  # provider -> tokens the model read per estimated token
        # (provider, conversation) -> (most tokens read, conversation size then)
        self._server_read: dict[Any, tuple[int, int]] = {}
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

    async def intervened(self, key: str, detail: str | None = None, *, once: bool = False) -> None:
        """A guardrail stopped or flagged something in this run (`once`: counted once, however many times it is seen)."""
        if once and key in self.interventions:
            return
        self.interventions.add(key)
        async with session_scope("tenant", self.run.tenant_id) as db:
            guardrail_events.record(db, key, tenant_id=self.run.tenant_id, organization_id=self.run.organization_id,
                                    alarm_id=self.run.alarm_id, detail=detail)
            await db.commit()

    async def related(self, alarm: Alarm, value: str) -> list[dict[str, Any]]:
        """The organization's other alarms of the last days with this value among their entities, an account or a host
        in any of its forms (as for cases); the newest first, each once."""
        if not value.strip():
            return []
        since = now() - timedelta(days=self.related_days)
        same = and_(AlarmEntity.alarm_id == Alarm.id, written_as(value))

        def entity(column):  # noqa: ANN001, ANN202
            return (select(column).where(same).order_by(AlarmEntity.type, AlarmEntity.value).limit(1)
                    .correlate(Alarm).scalar_subquery())

        async with session_scope("tenant", alarm.tenant_id) as db:
            rows = (await db.execute(
                select(Alarm.id, Alarm.external_ref, Alarm.title, Alarm.severity, Alarm.state, Alarm.outcome,
                       Alarm.created_at, Alarm.first_event_at, entity(AlarmEntity.type), entity(AlarmEntity.value))
                .where(Alarm.tenant_id == alarm.tenant_id, Alarm.organization_id == alarm.organization_id,
                       Alarm.id != alarm.id, Alarm.created_at >= since, exists().where(same))
                .order_by(Alarm.created_at.desc()).limit(RELATED_LIMIT))).all()
        return [{"id": str(r[0]), "reference": r[1], "title": r[2], "severity": r[3], "state": r[4], "outcome": r[5],
                 "first_event_at": (r[7] or r[6]).isoformat(),
                 "from_this_alarm": position(r[7] or r[6], alarm.first_event_at or alarm.created_at),
                 "created_at": r[6].isoformat(), "matched_as": r[8], "matched_value": r[9]} for r in rows]

    async def check_limits(self) -> None:
        """The organization's limits and the tenant's (app.ai.usage). A case whose alarms were analysed for it is never
        refused its verdict for the analyses of the hour."""
        async with session_scope("tenant", self.run.tenant_id) as db:
            over = await usage.exceeded(db, self.run.tenant_id, self.run.organization_id, besides=self.run,
                                        analyses=not self.run.case_analyses)
        if over is None:
            return
        if self.run.not_before is None:  # one that waited for room is counted once
            await self.intervened(over.guardrail, str(over.used))
        raise AnalysisFailed(over.code, "Hourly analysis limit reached." if over.code == "ai_limit_hourly"
                             else "Daily token limit reached.", over.until)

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
            try:
                written = await asyncio.to_thread(language.of_question, self.run.question, earlier[::-1])
            except Exception as exc:  # noqa: BLE001 - it only chooses the language: the request is worked on anyway
                emit_error("ai.language.failed", exc)
                written = None
            if written in LANG:
                return written
        if own in LANG:
            return own
        return tenant.default_language if tenant else "en"

    def _estimate(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> int:
        # `blocks` repeats a message with the model's reasoning: the model's own count corrects for it.
        plain = [{k: v for k, v in m.items() if k != "blocks"} for m in messages]
        return len(json.dumps([plain, tools], ensure_ascii=False, default=str)) // CHARS_PER_TOKEN

    def _tokens(self, provider: ProviderAccess, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> int:
        """The conversation's size in the model's tokens: the estimate, corrected by the model's own count."""
        return int(self._estimate(messages, tools) * self._scale.get(provider.id, 1.0))

    def _learn_scale(self, provider: ProviderAccess, messages, tools, read: int) -> None:  # noqa: ANN001
        """What the model reported it read, against the estimate of what was sent: the correction for next turns."""
        sent = self._estimate(messages, tools)
        if read < MIN_SERVER_WINDOW or sent <= 0:
            return  # no usage reported, or a figure no real conversation is (a test double, a proxy's placeholder)
        low, high = SCALE_LIMITS
        self._scale[provider.id] = min(high, max(low, read / sent))

    async def _fit(self, provider: ProviderAccess, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
                   ) -> None:
        """Keeps the conversation within the model's context window: when it would not fit, the oldest tool results
        (not the instructions, not the latest results) are shortened to what they found, in place, and the steps
        recorded; when even that is not enough, the run fails with `context_exceeded` rather than the model reading
        a conversation cut short by its server."""
        window = self.context_window = provider.context_window
        budget = int(window * CONTEXT_USE) - adapt.reply_limit(provider)
        if self._tokens(provider, messages, tools) <= budget:
            return
        results = [m for m in messages if m.get("role") == "tool" and not m.get("shortened")]
        shortened = []
        for m in results[:-KEEP_RECENT] if len(results) > KEEP_RECENT else []:
            step = _shorten(m)
            if step is not None:
                shortened.append(step)
            if self._tokens(provider, messages, tools) <= budget:
                break
        if shortened:
            self.context_shortened.update(shortened)
            emit("ai.context.shortened", run_id=str(self.run.id), steps=len(shortened), window=window)
        if self._tokens(provider, messages, tools) > budget:
            emit("ai.context.exceeded", run_id=str(self.run.id), window=window)
            raise AnalysisFailed("context_exceeded", f"The conversation exceeds the model's context window ({window} "
                                 "tokens) even with the oldest results shortened.")

    async def _chat(self, provider: ProviderAccess, messages, tools, force: str | None = None,
                    activity: str = "model", purpose: str | None = None) -> llm.Reply:
        """One turn of a model. `purpose`: what the request is for, in the log (else the activity)."""
        purpose = purpose or activity
        await self._fit(provider, messages, tools)
        await run_control.set_activity(self.run.id, activity, provider.name)
        # The verdict check and the classification are conversations of their own: their sizes are not compared.
        talk = purpose if purpose in OWN_CONVERSATION else "investigation"
        with_reasoning = any(m.get("blocks") for m in messages)
        silences = 0
        for attempt in range(max(MODEL_ATTEMPTS, RATE_ATTEMPTS)):
            began = time.monotonic()
            try:
                reply = await llm.chat(provider, messages, tools, force=force, transport=self.transport,
                                       silence_s=llm.SILENCE_S[min(silences, len(llm.SILENCE_S) - 1)])
                break
            except llm.LlmError as exc:
                await self.log("llm", purpose, provider=provider, ms=int((time.monotonic() - began) * 1000), outcome="failed",
                               error_code=exc.code)
                if exc.code in RETRYABLE and attempt < MODEL_ATTEMPTS - 1:
                    silences += exc.code == "llm_timeout"
                    emit("ai.model.retried", run_id=str(self.run.id), error_code=exc.code)
                    await asyncio.sleep(RETRY_AFTER_S * 3 ** attempt)
                    continue
                if exc.code == "llm_rate_limited" and attempt < RATE_ATTEMPTS - 1:
                    emit("ai.model.retried", run_id=str(self.run.id), error_code=exc.code)
                    wait = exc.retry_after if exc.retry_after is not None else RATE_WAIT_S * (attempt + 1)
                    await asyncio.sleep(min(max(wait, 0), RATE_WAIT_MAX_S))
                    continue
                raise AnalysisFailed(exc.code, str(exc)) from exc
        if with_reasoning and not any(m.get("blocks") for m in messages):
            self._server_read.pop((provider.id, talk), None)  # the reasoning was left out: fewer tokens, nothing cut
        read = reply.input_tokens - reply.asked_before
        self._check_server_window(provider, messages, tools, read, talk)
        self._learn_scale(provider, messages, tools, read)
        if read >= provider.context_window * 0.98 and not self.context_cut:
            # The model read as much as its window holds: its server likely cut the conversation itself.
            self.context_cut = True
            emit("ai.context.truncated", run_id=str(self.run.id), window=provider.context_window,
                 input_tokens=read)
        self.input_tokens += reply.input_tokens
        self.output_tokens += reply.output_tokens
        self.cached_tokens += reply.cached_tokens
        await self.log("llm", purpose, provider=provider, tokens=(reply.input_tokens, reply.output_tokens),
                       ms=reply.duration_ms)
        if reply.truncated:
            emit("ai.reply.truncated", run_id=str(self.run.id), purpose=purpose, provider=provider.name, model=provider.model,
                 limit=adapt.reply_limit(provider), output_tokens=reply.output_tokens,
                 reasoning_tokens=reply.reasoning_tokens, answer_chars=reply.answer_chars, filled_by=_filled_by(reply))
            await self.intervened("reply_limit", provider.name)
        return reply

    def _check_server_window(self, provider: ProviderAccess, messages, tools, read: int,  # noqa: ANN001
                             talk: str = "investigation") -> None:
        """Any provider whose server reads less than the conversation (a context smaller than the one set in the
        provider, e.g. Ollama's default 4,096 when OLLAMA_CONTEXT_LENGTH is not set) cuts its start: the instructions
        and the tools. Seen as the tokens the model reads that stop growing while the conversation grows: the run
        stops with a reason instead of turning without tools until its step limit."""
        if read < MIN_SERVER_WINDOW:
            return  # no usage reported, or a figure no real context is (a test double, a proxy's placeholder)
        sent = self._estimate(messages, tools)
        peak, sent_at_peak = self._server_read.get((provider.id, talk), (0, 0))
        if read > peak * PLATEAU or sent < sent_at_peak:
            self._server_read[provider.id, talk] = (read, sent)  # still growing, or the conversation was shortened
            return
        if sent - sent_at_peak >= PLATEAU_GROWTH:
            emit("ai.context.cut_by_server", run_id=str(self.run.id), window=provider.context_window, read=read)
            raise AnalysisFailed("context_cut_by_server", f"The model's server reads at most about {read} tokens of "
                                 f"the conversation (the provider is set to {provider.context_window}): it cuts the "
                                 "start, the instructions and the tools.")

    def context(self) -> dict[str, Any] | None:
        """What the run's result says of the context window, when it mattered."""
        if not self.context_shortened and not self.context_cut:
            return None
        return {"shortened": sorted(self.context_shortened), "cut": self.context_cut, "window": self.context_window}

    async def _tool(self, call: dict[str, Any], alarm: Alarm) -> Any:
        args = call["arguments"] or {}
        if call["name"] == "related_alarms":
            value = str(args.get("value", ""))
            found = await self.related(alarm, value)
            self.steps.append({"tool": "related_alarms", "summary": f"{value}: {len(found)}"})
            return found
        return {"error": "unknown_tool"}


def _filled_by(reply: llm.Reply) -> str:
    """What took most of a reply that was cut: its reasoning, or what it was writing (a model that repeats itself).
    Unknown when the provider says neither (some count the reasoning in the reply without saying so)."""
    half = reply.output_tokens / 2
    if reply.reasoning_tokens and reply.reasoning_tokens >= half:
        return "reasoning"
    return "answer" if reply.answer_chars / llm.CHARS_PER_TOKEN >= half else "unknown"


PARALLEL_LOCK = 7_310_001  # advisory lock serializing the start of AI runs (the parallel limit is counted under it)
WAIT_FOR_SLOT_S = 3.0


async def _take(run_id: uuid.UUID) -> AiRun | str:
    """Starts a queued run once fewer than the platform's parallel limit are running; until then it waits (the job
    stays with this worker, the run stays queued: the queue and System status show it waiting). Returns the run, or
    the status of a run that is not queued any more (taken by another worker, stopped, gone)."""
    from app.ai import turns
    from app.ai.settings import parallel_runs  # settings reads providers, which build on this module
    while True:
        limit = await parallel_runs()
        async with session_scope("platform") as pdb:
            run = await pdb.get(AiRun, run_id)
            if run is None:
                return "missing"
            if run.status != "queued":
                return run.status
            if await pdb.scalar(select(AiRun.id).where(AiRun.id == run_id, turns.may_start())) is None:
                return run.status  # turned off since: it stays queued, for when the organization is at work again
            # Counted and claimed under one lock: two workers never both see a free slot.
            await pdb.execute(select(func.pg_advisory_xact_lock(PARALLEL_LOCK)))
            running = await pdb.scalar(select(func.count()).select_from(AiRun).where(AiRun.status == "running"))
            if running < limit:
                taken = await pdb.execute(update(AiRun).where(AiRun.id == run_id, AiRun.status == "queued")
                                          .values(status="running", started_at=now()))
                await pdb.commit()
                if taken.rowcount != 1:
                    return run.status
                await pdb.refresh(run)
                return run
            await pdb.rollback()
        await asyncio.sleep(WAIT_FOR_SLOT_S)


async def run_in_turn(run_id: uuid.UUID, stopping: asyncio.Event | None = None) -> str:
    """A job of the worker: one free place, one investigation, the first of the queue (app.ai.turns). When that is not the
    run of this job, this one goes back to the queue: no job is lost, and a run handed over twice is taken once. `stopping`: the
    worker is ending, nothing begins; the run stays queued, and the scheduler hands it over again."""
    from app.ai import runs, turns
    from app.ai.settings import parallel_runs
    from app.cases import analyses
    if await analyses.waits(run_id):  # a case's analyses join the queue at once, not when a place is free
        return "waiting"
    while True:
        if stopping is not None and stopping.is_set():
            return "queued"
        async with session_scope("platform") as pdb:
            queue = await turns.waiting(pdb)
            running = await pdb.scalar(select(func.count()).select_from(AiRun).where(AiRun.status == "running"))
        if run_id not in queue:
            return await run_analysis(run_id)  # taken, stopped, or not to start now: it says which
        if running < await parallel_runs():
            break
        await asyncio.sleep(WAIT_FOR_SLOT_S)
    if queue[0] != run_id:
        await runs.enqueue(run_id)
    return await run_analysis(queue[0])


async def run_analysis(run_id: uuid.UUID, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """Run one queued investigation (worker). Returns the final status. Safe to call twice: a run is taken once."""
    from app.cases import analyses  # cases build on the investigation's results
    if await analyses.waits(run_id):
        return "waiting"  # for the investigations of its case's other alarms; handed over again when they end
    run = await _take(run_id)
    if not isinstance(run, AiRun):
        return run
    bind_context(tenant_id=run.tenant_id, alarm_id=run.alarm_id, run_id=run.id)
    if run.kind != "investigation":  # an analysis or a question of the retired assistant, queued before 0.6
        async with session_scope("tenant", run.tenant_id) as db:
            await db.execute(update(AiRun).where(AiRun.id == run.id).values(
                status="failed", error_code="retired", error_message="The AI assistant was retired.",
                finished_at=now()))
            await db.commit()
        return "failed"
    from app.investigation.agent import InvestigationRunner  # the agent builds on this module
    runner: Runner = InvestigationRunner(run, transport)
    values: dict[str, Any]
    try:
        result = await _until_stopped(run.id, runner.execute())
        values = {"status": "succeeded", "result": result}
        outcome = (result.get("verdict") or {}).get("outcome")
        emit("ai.analysis.completed", kind=run.kind, mode=result["mode"], outcome=outcome,
             input_tokens=runner.input_tokens, output_tokens=runner.output_tokens, cached_tokens=runner.cached_tokens)
    except AnalysisFailed as exc:
        if exc.until is not None and await _wait_for_room(run, exc.until):
            return "queued"
        values = {"status": "failed", "error_code": exc.code, "error_message": str(exc)[:500],
                  "result": {"steps": runner.steps} if runner.steps else None}
        emit("ai.analysis.failed", kind=run.kind, error_code=exc.code)
    except Exception as exc:  # noqa: BLE001 - a run must end in a final state
        values = {"status": "failed", "error_code": "internal_error", "error_message": type(exc).__name__}
        emit_error("ai.run.failed", exc, run_id=str(run.id), kind=run.kind)  # with the stack: a defect to fix
    # What the review queue shows: a verdict to approve, or work for an analyst.
    verdict = (values.get("result") or {}).get("verdict") if values["status"] == "succeeded" else None
    async with session_scope("tenant", run.tenant_id) as db:
        # Its case and the alarms the verdict links first (app/cases/locks.py), then the run, as they are now: the alarm may
        # have joined or left a case meanwhile, and the run become the case's.
        chain = (verdict or {}).get("chain") or {}
        chained = [uuid.UUID(x["alarm_id"]) for x in [*(chain.get("alarms") or []), *(chain.get("unproven") or [])]
                   if x.get("alarm_id")]
        await lock_with_case(db, run.alarm_id, await db.scalar(select(AiRun.case_id).where(AiRun.id == run.id)), chained)
        run = await db.get(AiRun, run.id, populate_existing=True) or run
        # About one alarm of a case: the case's verdict decides, nothing follows from this one alone.
        alarm = await db.get(Alarm, run.alarm_id, populate_existing=True)
        gone = run.of_case and (alarm is None or alarm.case_id != run.case_id or run.case_id is None)  # it left the case
        for_case = gone or analyses.alone(run, alarm)
        if values["status"] == "failed":
            nobody = for_case or values["error_code"] == "alarm_closed"  # nothing for an analyst to look at
            values["review_state"] = None if nobody else await standing.state_when_failed(db, run, values.get("error_code"))
        elif for_case:
            values["review_state"] = "superseded" if gone else "in_case"
        else:
            values["review_state"] = "awaiting" if verdict and not verdict["needs_analyst"] else "needs_analyst"
        # Only a run still running is ended here: one already ended as interrupted (lease lost) is left as it is.
        ended = await db.execute(update(AiRun).where(AiRun.id == run.id, AiRun.status == "running").values(
            **values, finished_at=now(), input_tokens=runner.input_tokens, output_tokens=runner.output_tokens))
        if ended.rowcount != 1:
            await db.rollback()
            emit("ai.run.result_discarded", run_id=str(run.id), status=values["status"])
            await run_control.clear(run.id)
            return "interrupted"
        await run_control.end_running_steps(db, run.id, values.get("error_code") or "interrupted")
        # In the timeline, the verdict comes before what follows from it (the case, an automatic approval).
        result = values.get("result") or {}
        if values["status"] == "succeeded":
            from app.investigation.agent import journal_text as verdict_text
            verdict = result["verdict"]
            body = verdict_text(result)
            details = {"run_id": str(run.id), "outcome": verdict["outcome"],
                       "confidence": verdict["confidence"], "mode": result["mode"]}
            history.record(db, run.tenant_id, run.alarm_id, "ai_investigation", body, label="AI", **details)
        else:
            history.ai_failed(db, run, values["error_code"], values.get("error_message") or "")
        await db.flush()
        if values["status"] == "succeeded" and not for_case:
            await _chain(db, run.alarm_id, values["result"]["verdict"])
        if values.get("review_state") == "awaiting":
            from app.investigation.review import auto_approve  # the investigation builds on this module
            try:
                async with db.begin_nested():  # a failure leaves the verdict waiting for an analyst
                    await auto_approve(db, run.id, run.alarm_id, values["result"]["verdict"])
            except Exception as exc:  # noqa: BLE001 - the verdict is stored; an analyst approves it
                emit_error("ai.auto_approval.failed", exc, run_id=str(run.id))
        from app.cases import left_out
        started = left_out.started(db)
        await db.commit()
    if started:
        from app.ai import runs as ai_runs
        for run_id_ in started:
            await ai_runs.enqueue(run_id_)
    await run_control.clear(run.id)  # after the commit: the lease holds the run until its result is stored
    await _after_case_analysis(run)
    if gone and run.case_id is not None and values.get("error_code") != "stopped":
        await _start_for_case(run, verdict=True)  # the case is left without the verdict this was to give
    elif values["status"] == "succeeded" and not for_case:
        await _start_for_case(run)
    return values["status"]


async def _wait_for_room(run: AiRun, until: datetime) -> bool:
    """An investigation nobody asked for, over a usage limit, goes back to the queue until there is room: refused, its
    alarm would never be investigated. What an analyst asks for is refused at once: the analyst reads why."""
    from app.ai import turns
    if now() - run.created_at > LIMIT_WAIT:
        return False
    until = min(max(until, now() + timedelta(seconds=30)), now() + LIMIT_RETRY)
    async with session_scope("tenant", run.tenant_id) as db:
        back = await db.execute(update(AiRun).where(AiRun.id == run.id, AiRun.status == "running", turns.on_its_own()).values(
            status="queued", started_at=None, not_before=until))
        await db.commit()
    if back.rowcount != 1:
        return False
    await run_control.clear(run.id)
    emit("ai.analysis.postponed", run_id=str(run.id), until=until.isoformat())
    return True


async def _chain(db, alarm_id: uuid.UUID, verdict: dict[str, Any]) -> None:
    """The verdict's chain as a proposal (the linked alarms join the case to verify), in a savepoint: a failure is
    logged and never loses the verdict."""
    chain = verdict.get("chain") or {}
    if not chain.get("alarms") and not chain.get("unproven"):
        return
    from app.cases import chains  # cases build on the investigation's results
    try:
        async with db.begin_nested():
            await chains.propose(db, alarm_id, verdict)
    except Exception as exc:  # noqa: BLE001 - the verdict is stored anyway; the case can be formed by an analyst
        emit_error("case.chain.failed", exc)


async def _after_case_analysis(run: AiRun) -> None:
    from app.cases import analyses
    try:
        async with session_scope("tenant", run.tenant_id) as db:  # a run already started may have become one meanwhile
            now_run = await db.get(AiRun, run.id)
            if now_run is None:
                return
        await analyses.ended(now_run)
    except Exception as exc:  # noqa: BLE001 - the scheduler hands the case's run over again
        emit_error("case.analyses.failed", exc, run_id=str(run.id))


async def _start_for_case(run: AiRun, verdict: bool = False) -> None:
    """After a run of a case, where the investigations start on their own: the assessment of the alarms that joined
    meanwhile, once the policy approved the verdict; or (`verdict`) a new verdict."""
    from app.ai import runs as ai_runs
    from app.cases import case_runs  # cases build on the investigation's results
    try:
        async with session_scope("tenant", run.tenant_id) as db:
            next_run = None
            if verdict:
                case = await db.get(Case, run.case_id)
                next_run = await case_runs.request_verdict(db, case) if case is not None else None
            elif (ended := await db.get(AiRun, run.id)) is not None and ended.review_state == "approved":
                next_run = await case_runs.after_decision(db, ended.case_id)
            await db.commit()
        if next_run:
            await ai_runs.enqueue(next_run)
    except Exception as exc:  # noqa: BLE001 - the alarms stay to verify; an analyst can request a follow-up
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


def _shorten(message: dict[str, Any]) -> int | None:
    """A tool result reduced to what it found (status, rows, columns, the first rows), in place; its step number."""
    try:
        data = json.loads(message.get("content") or "")
    except (TypeError, ValueError):
        data = None
    message["shortened"] = True
    if not isinstance(data, dict):
        message["content"] = json.dumps({"shortened": True, "note": "Result shortened to fit the context window."})
        return None
    keep = {k: data[k] for k in ("step", "status", "reason", "message", "row_count", "columns", "top_values")
            if k in data}
    for k in ("rows", "records", "alarms"):
        if isinstance(data.get(k), list):
            keep[k] = data[k][:3]
    if "answer" in data:
        keep["answer"] = str(data["answer"])[:400]
    keep["shortened"] = True
    keep["note"] = "Shortened to fit the context window: what it found is above; the full result is in the trace."
    message["content"] = json.dumps(keep, ensure_ascii=False, default=str)[:2000]
    step = data.get("step")
    return step if isinstance(step, int) else None

