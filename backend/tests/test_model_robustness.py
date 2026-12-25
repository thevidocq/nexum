"""What a model's API may answer, or refuse, without the investigation being lost."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.ai import adapt, engine, llm, mentis, run_control
from app.ai.providers import ProviderAccess
from app.core.db import session_scope
from app.core.errors import Conflict
from app.investigation import review, verdict_check
from app.investigation.agent import VERDICT_TURNS, _confidence
from app.investigation.linked import LinkedAlarms
from app.services.context import Actor
from tests.conftest import owner_conn
from tests.test_investigation import Fakes, _triage, simulated  # noqa: F401  (fixture)
from tests.test_llm_stream import sse
from tests.test_verdict_check import _start

TOOL = {"name": "report", "description": "d", "parameters": {"type": "object", "properties": {"ok": {"type": "boolean"}}}}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    adapt.forget()
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    yield
    adapt.forget()


def _p(kind: str = "openai_compatible", window: int = 128_000) -> ProviderAccess:
    return ProviderAccess(uuid.uuid4(), "Model", kind, "m-1", "http://llm.local/v1", None, window, "sk")


async def _ask(server, kind: str = "openai_compatible", messages: list | None = None) -> llm.Reply:
    return await llm.chat(_p(kind), messages or [{"role": "user", "content": "go"}], [TOOL],
                          transport=httpx.MockTransport(server))


async def test_anthropic_is_never_sent_an_empty_message():
    """A reply cut before its first word leaves an empty message: Anthropic refuses the whole conversation for it."""
    sent = {}

    def server(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"content": [], "stop_reason": "model_context_window_exceeded", "usage": {}})
    reply = await _ask(server, "anthropic", [
        {"role": "user", "content": "go"}, {"role": "assistant", "content": ""}, {"role": "user", "content": "Shorter."},
        {"role": "assistant", "content": "\n", "tool_calls": [{"id": "t", "name": "report", "arguments": {}}]},
        {"role": "tool", "tool_call_id": "t", "name": "report", "content": "{}"}])
    assert [m["role"] for m in sent["messages"]] == ["user", "user", "assistant", "user"]
    assert [b["type"] for b in sent["messages"][2]["content"]] == ["tool_use"]
    assert reply.truncated


@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize(("given", "read"), [({"ok": True}, {"ok": True}), ('{"ok": true}', {"ok": True}), ('["a"]', {}),
                                             ('"text"', {}), ("null", {}), ("3", {}), ('{"ok": tr', {})])
async def test_arguments_are_always_an_object(given, read, stream):
    """Given as an object rather than as its text, or not an object at all: never a crash that ends the run."""
    call = {"index": 0, "id": "x", "function": {"name": "report", "arguments": given}}
    usage = {"prompt_tokens": None, "completion_tokens": None}

    def server(request: httpx.Request) -> httpx.Response:
        if stream:
            return sse([{"choices": [{"index": 0, "delta": {"tool_calls": [call]}, "finish_reason": "tool_calls"}],
                         "usage": usage}, "[DONE]"])
        return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [call]}}], "usage": usage})
    reply = await _ask(server)
    assert reply.tool_calls[0]["arguments"] == read and (reply.input_tokens, reply.output_tokens) == (0, 0)


@pytest.mark.parametrize("index", [{}, {"index": 0}])
async def test_two_calls_streamed_without_their_own_index_stay_two(index):
    def part(**function) -> dict:
        return {**index, "function": function}

    def server(request: httpx.Request) -> httpx.Response:
        parts = [{**part(name="report", arguments=""), "id": "a"}, part(arguments='{"ok": '), part(arguments="true}"),
                 {**part(name="report", arguments='{"ok": false}'), "id": "b"}]
        return sse([{"choices": [{"index": 0, "delta": {"tool_calls": [p]}}]} for p in parts] + ["[DONE]"])
    reply = await _ask(server)
    assert [(c["id"], c["name"], c["arguments"]) for c in reply.tool_calls] == [
        ("a", "report", {"ok": True}), ("b", "report", {"ok": False})]


@pytest.mark.parametrize(("message", "code"), [
    ("This model's maximum context length is 128000 tokens. However, your messages resulted in 130000.", "context_exceeded"),
    ("prompt is too long: 210000 tokens > 200000 maximum", "context_exceeded"),
    ("max_tokens is too large: 24000. This model supports at most 16384 completion tokens.", "llm_request_rejected"),
    ("The model `gpt-9` does not exist or you do not have access to it.", "llm_model_not_found"),
    ("Invalid model: mistral-huge", "llm_model_not_found"),
    ("invalid model ID", "llm_model_not_found")])
async def test_a_refusal_says_what_it_is_about(message, code):
    """Every refusal names the model: only one that says it does not exist sends the administrator to change it."""
    with pytest.raises(llm.LlmError) as exc:
        await _ask(lambda r: httpx.Response(400, json={"error": {"message": message}}))
    assert exc.value.code == code


# --- The size of a conversation ---------------------------------------------------------------------------------------

@pytest.fixture
def run(monkeypatch):
    """A run whose model is `server`; nothing is stored."""
    async def nothing(*_, **__) -> None: ...
    monkeypatch.setattr(engine.Runner, "log", nothing)
    monkeypatch.setattr(engine.run_control, "set_activity", nothing)
    return lambda server: engine.Runner(SimpleNamespace(id=uuid.uuid4()), httpx.MockTransport(server))


class Reasons:
    """A model that takes no temperature and no forced tool, and reads again its own reasoning (6,000 tokens a turn)
    unless what comes before it changed. `words`: the replies it gives in words before calling a tool."""

    def __init__(self, words: tuple[int, ...] = ()):
        self.words, self.accepted, self.sent, self.bound = words, 0, [], {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if "temperature" in body or "tool_choice" in body:
            return httpx.Response(400, json={"error": {"message": "temperature, tool_choice: not supported"}})
        plain = [[m["role"], json.dumps(m["content"]).replace(', "cache_control": {"type": "ephemeral"}', "")
                  if isinstance(m["content"], list) else m["content"]] for m in body["messages"]]
        reasoning = [i for i, m in enumerate(body["messages"]) if isinstance(m["content"], list)
                     and m["content"][0]["type"] == "thinking"]
        if any(self.bound[body["messages"][i]["content"][0]["signature"]] != i for i in reasoning):
            return httpx.Response(400, json={"error": {"message": "The block is bound to a different conversation."}})
        self.sent.append(body)
        self.accepted += 1
        self.bound[str(self.accepted)] = len(plain)
        call = {"type": "text", "text": "Fine."} if self.accepted in self.words else {
            "type": "tool_use", "id": f"t{self.accepted}", "name": "report", "input": {"ok": True}}
        return httpx.Response(200, json={
            "content": [{"type": "thinking", "thinking": "", "signature": str(self.accepted)}, call],
            "usage": {"input_tokens": len(json.dumps(plain)) // 3 + 6000 * len(reasoning), "output_tokens": 10}})


def _turn(messages: list, reply: llm.Reply, result: int) -> None:
    messages += [reply.message(), {"role": "tool", "tool_call_id": reply.tool_calls[0]["id"], "name": "report",
                                   "content": "z " * result}]


async def test_reasoning_left_out_is_not_a_conversation_cut_by_the_server(run):
    runner, p = run(Reasons()), _p("anthropic", 200_000)
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "x " * 3000}]
    for i in range(4):
        reply = await runner._chat(p, messages, [TOOL])
        if i == 2:  # an answer of Mentis that arrived meanwhile goes before the reply, whose reasoning no longer holds
            messages.append({"role": "user", "content": "y " * 1500})
        _turn(messages, reply, 1500)
    assert runner.context() is None


async def test_a_turn_asked_twice_does_not_count_as_a_conversation_twice_as_long(run):
    server = Reasons(words=(1,))
    runner, p = run(server), _p("anthropic", 200_000)
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "x " * 9000}]
    first = await runner._chat(p, messages, [TOOL], force="report")
    assert len(server.sent) == 2 and first.input_tokens > 2 * 6000 and first.asked_before
    _turn(messages, first, 3000)
    await runner._chat(p, messages, [TOOL], force="report")
    assert runner._scale[p.id] < 1.9 and runner.input_tokens > first.input_tokens  # both requests are counted as spent


async def test_the_verdict_check_is_not_compared_with_the_investigation(run):
    """The same model checks the verdict on rows of digits (more tokens for the same characters)."""
    def server(request: httpx.Request) -> httpx.Response:
        text = json.dumps(json.loads(request.content)["messages"])
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}], "usage": {
            "prompt_tokens": len(text) // (2 if "0f3a" in text else 4), "completion_tokens": 1}})
    runner, p = run(server), _p()
    messages = [{"role": "user", "content": "word " * 14000}]
    await runner._chat(p, messages, [])
    await runner._chat(p, [{"role": "user", "content": "0f3a" * 16000}], [], activity="check")
    await runner._chat(p, [*messages, {"role": "user", "content": "Correct it."}], [])


@pytest.mark.parametrize("window", [64_000, 128_000])
async def test_the_room_for_the_reasoning_is_part_of_the_window(run, window):
    server = Reasons()
    p = _p("anthropic", window)
    await run(server)._chat(p, [{"role": "user", "content": "x"}], [TOOL], max_tokens=8000)
    most = 0
    for size in range(window, window * 3, 3000):
        try:
            await run(server)._chat(p, [{"role": "user", "content": "a" * size}], [TOOL], max_tokens=8000)
        except engine.AnalysisFailed as exc:
            assert exc.code == "context_exceeded"
            break
        most = size // 3 + server.sent[-1]["max_tokens"]
    assert window * 0.8 < most <= window


# --- Whole investigations ---------------------------------------------------------------------------------------------

VERDICT = {"outcome": "benign", "confidence": 0.95, "summary": "a.ferri signed in from home.", "analysis": "Nothing else.",
           "evidence": [], "category": "identity_access", "severity": {"value": "low", "reason": "Known address."},
           "questions": [{"question": "Did the sign-in succeed?", "status": "confirmed", "answer": "Yes.", "steps": []}],
           "events": [], "source_update": {"comment": "a.ferri signed in from home."}}


class Scripted(Fakes):
    """The investigation's turns as `turn(number, body)` gives them: a tool call (name, arguments) or a response."""

    def __init__(self, turn, source=None):
        super().__init__()
        self.turn, self.source = turn, source

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            got = await super().handle_async_request(request)
            if self.source and request.url.path.endswith("/query"):
                await got.aread()
                return httpx.Response(got.status_code, text=self.source(got.text))
            return got
        body = json.loads(request.content)
        if fixed := _triage(body):
            return fixed
        self.sent.append(body)
        given = self.turn(len(self.sent), body)
        if isinstance(given, httpx.Response):
            return given
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"c{len(self.sent)}", "type": "function", "function": {
            "name": given[0], "arguments": json.dumps(given[1])}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 100, "completion_tokens": 20}})


async def _investigate(client, model: Scripted) -> dict:
    w, run_id = await _start(client, "off")
    await engine.run_analysis(uuid.UUID(run_id), transport=model)
    return (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]


async def test_characters_the_database_refuses_do_not_lose_the_investigation(client, simulated):  # noqa: F811
    """A NUL in a log line or in the model's words, half of an emoji: replaced, the rest is kept."""
    def turn(n: int, _) -> tuple:
        return ("query_source", {"query": "SigninLogs | take 3", "purpose": "Sign-ins \x00"}) if n == 1 else (
            "propose_verdict", {**VERDICT, "summary": "a.ferri \x00 ran \ud83d a command."})
    model = Scripted(turn, source=lambda text: text.replace("bancaorizzonte", "banca\\u0000orizzonte"))
    inv = await _investigate(client, model)
    assert inv["status"] == "succeeded", (inv["error_code"], inv["error_message"])
    assert inv["result"]["verdict"]["summary"] == "a.ferri \ufffd ran \ufffd a command."
    query = next(s for s in inv["steps"] if s["kind"] == "query")
    assert query["status"] == "ok" and "banca\ufffdorizzonte" in json.dumps(query["data"]["sample"], ensure_ascii=False)


async def test_a_refusal_with_such_characters_ends_the_run(client, simulated):  # noqa: F811
    inv = await _investigate(client, Scripted(lambda n, _: httpx.Response(400, text="bad \x00 request")))
    assert (inv["status"], inv["error_code"]) == ("failed", "llm_request_rejected")


@pytest.mark.parametrize(("given", "read"), [(0.85, 0.85), (1, 1.0), (40, 0.4), ("92", 0.92), (100, 1.0), (250, 0.0), (-1, 0.0),
                                             (float("nan"), 0.0), ("high", 0.0), (None, 0.0)])
def test_a_confidence_given_as_a_percentage_is_never_certainty(given, read):
    assert _confidence(given) == read


async def test_the_rows_sent_to_the_model_keep_their_limit_everywhere(client, simulated):  # noqa: F811
    """The guardrail *Rows sent to the model*: in the investigation, in what a follow-up reads of it, in the check."""
    checks = []

    class WithCheck(Scripted):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.host == "llm.local" and '"report_check"' in (body := request.content.decode()):
                checks.append(json.loads(body)["messages"][1]["content"])
            return await super().handle_async_request(request)

    def turn(n: int, _) -> tuple:
        return ("query_source", {"query": "SigninLogs | take 21", "purpose": "Sign-ins", "start": start}) if n == 1 else (
            "propose_verdict", VERDICT)
    start = (datetime.now(UTC) - timedelta(days=5)).isoformat()
    w, run_id = await _start(client, "warn")
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "data": {"raw_logs": True, "exclude_llm": False}, "guardrails": {**t["effective"]["guardrails"], "model_rows": 5}}})
    assert r.status_code == 200, r.text
    url = f"/api/v1/alarms/{w['alarm']}/investigations"
    first = WithCheck(turn)
    assert await engine.run_analysis(uuid.UUID(run_id), transport=first) == "succeeded"
    result = json.loads(next(m["content"] for m in first.sent[1]["messages"] if m["role"] == "tool"))
    assert result["row_count"] == 21 and len(result["rows"]) == 5, result
    checked = json.loads(checks[0].split("EVIDENCE:\n")[1])
    assert [(len(s["rows"]), s["rows_shown"], s["row_count"]) for s in checked if s["kind"] == "query"] == [(5, 5, 21)]
    again = (await client.post(url, json={"request": "Other hosts?"})).json()
    second = WithCheck(turn)
    assert await engine.run_analysis(uuid.UUID(again["id"]), transport=second) == "succeeded"
    so_far = next(m["content"] for m in second.sent[0]["messages"] if "The investigation so far" in m["content"])
    steps = json.loads(so_far.split(":\n", 1)[1].split("\n\n")[0])
    assert [len(s["result"]["rows"]) for s in steps if "result" in s] == [5]


async def test_a_rate_limit_is_waited_out(run, monkeypatch):
    waits = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
    monkeypatch.setattr(engine.asyncio, "sleep", sleep)
    replies = [httpx.Response(429, headers={"retry-after": "7"}, text="slow down"), httpx.Response(429, text="slow down"),
               httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})]
    assert (await run(lambda r: replies.pop(0))._chat(_p(), [{"role": "user", "content": "x"}], [])).text == "ok"
    assert waits == [7, 2 * engine.RATE_WAIT_S]
    waits.clear()
    with pytest.raises(engine.AnalysisFailed) as exc:  # not forever
        await run(lambda r: httpx.Response(429, headers={"retry-after": "9000"}))._chat(
            _p(), [{"role": "user", "content": "x"}], [])
    assert exc.value.code == "llm_rate_limited" and waits == [engine.RATE_WAIT_MAX_S] * (engine.RATE_ATTEMPTS - 1)
    waits.clear()
    with pytest.raises(engine.AnalysisFailed) as exc:  # no credit left: waiting does not help
        await run(lambda r: httpx.Response(429, text="insufficient_quota"))._chat(_p(), [{"role": "user", "content": "x"}], [])
    assert exc.value.code == "llm_no_credit" and not waits


async def test_a_spent_budget_leaves_every_turn_of_the_verdict(client, simulated):  # noqa: F811
    """Four turns for the verdict, whatever ended the screening; one that never gives it ends the run."""
    w, run_id = await _start(client, "off")
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "queries": {**t["effective"]["queries"], "max_queries": 1}}})
    model = Scripted(lambda n, _: ("query_source", {"query": f"SigninLogs | take {n}", "purpose": "More"}))
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "failed"
    assert [bool(b.get("tool_choice")) for b in model.sent] == [False, False, *[True] * VERDICT_TURNS]
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert (inv["error_code"], inv["review_state"]) == ("no_result", "needs_analyst")


async def test_a_verdict_beside_one_sent_back_is_not_taken(client, simulated):  # noqa: F811
    """Two verdicts in one reply: the second does not know what the first was sent back for."""
    def turn(n: int, _) -> httpx.Response:
        part = {k: v for k, v in VERDICT.items() if k != "severity"}
        given = [part, {**VERDICT, "summary": "Beside."}] if n == 1 else [{**VERDICT, "summary": "Completed."}]
        return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [
            {"id": f"c{n}{i}", "function": {"name": "propose_verdict", "arguments": json.dumps(v)}}
            for i, v in enumerate(given)]}}]})
    model = Scripted(turn)
    inv = await _investigate(client, model)
    assert inv["result"]["verdict"]["summary"] == "Completed."
    answers = [json.loads(m["content"])["status"] for m in model.sent[1]["messages"] if m["role"] == "tool"]
    assert answers == ["incomplete", "not_read"]


async def test_a_held_query_run_by_two_analysts_reaches_the_source_once(client, simulated):  # noqa: F811
    w, run_id = await _start(client, "off")
    model = Scripted(lambda n, _: ("query_source", {"query": "SigninLogs | take 2", "purpose": "Long", "start": "2020-01-01"})
                     if n == 1 else ("propose_verdict", VERDICT))
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    asked = []

    class Slow(Fakes):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/query"):
                asked.append(1)
                await asyncio.sleep(0.3)
            return await super().handle_async_request(request)

    async def approve() -> str:
        async with session_scope("tenant", w["tid"]) as db:
            actor = Actor(user_id=None, tenant_id=w["tid"], role="tenant_admin", label="a", all_organizations=True)
            try:
                step = await review.run_held(db, actor, w["alarm"], uuid.UUID(run_id), 2, 1, None, transport=Slow())
            except Conflict as exc:
                return exc.code
            await db.commit()
            return step.status
    assert sorted(await asyncio.gather(approve(), approve())) == ["ok", "version_conflict"] and len(asked) == 1


async def test_an_investigation_in_progress_is_shown_without_redis(client, simulated, monkeypatch):  # noqa: F811
    w, run_id = await _start(client, "off")
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'running', started_at = now() WHERE id = %s", (run_id,))

    class Down:
        async def mget(self, *_, **__):
            raise RedisConnectionError("down")
        set = mget
    monkeypatch.setattr(run_control, "get_redis", Down)
    r = await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")
    assert r.status_code == 200 and r.json()[0]["status"] == "running" and r.json()[0]["activity"] is None
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/stop")
    assert r.status_code == 503 and r.json()["error"]["code"] == "service_unavailable"  # not stopped, and it says so


async def test_the_check_reads_a_query_an_analyst_ran(client, simulated):  # noqa: F811
    """Raw logs off: the agent reads the most frequent values of a held query run later, and so does the checker."""
    w, run_id = await _start(client, "off")
    url = f"/api/v1/alarms/{w['alarm']}/investigations"
    held = Scripted(lambda n, _: ("query_source", {"query": "SigninLogs | take 2", "purpose": "Long", "start": "2020-01-01"})
                    if n == 1 else ("propose_verdict", VERDICT))
    assert await engine.run_analysis(uuid.UUID(run_id), transport=held) == "succeeded"
    async with session_scope("tenant", w["tid"]) as db:
        actor = Actor(user_id=None, tenant_id=w["tid"], role="tenant_admin", label="a", all_organizations=True)
        await review.run_held(db, actor, w["alarm"], uuid.UUID(run_id), 2, 1, None, transport=Fakes())
        await db.commit()
    again = (await client.post(url, json={"request": "What does it show?"})).json()
    with owner_conn() as c:
        c.execute("UPDATE ai_settings SET data = jsonb_set(data, '{verdict_check,mode}', '\"warn\"')")
    checks = []

    class WithCheck(Scripted):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.host == "llm.local" and '"report_check"' in (body := request.content.decode()):
                checks.append(json.loads(json.loads(body)["messages"][1]["content"].split("EVIDENCE:\n")[1]))
            return await super().handle_async_request(request)
    model = WithCheck(lambda *_: ("propose_verdict", VERDICT))
    assert await engine.run_analysis(uuid.UUID(again["id"]), transport=model) == "succeeded"
    query = next(s for s in checks[0] if s["kind"] == "query")
    assert query["row_count"] == 2 and query["top_values"] and "rows" not in query


@pytest.mark.parametrize("answer", [None, {"status": "pending"}, {"status": "ok", "content": ["a"]}])
async def test_an_answer_of_mentis_of_another_shape_is_a_failed_consultation(answer):
    """Not an unexpected error, which would end the investigation."""
    def server(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"chat": {"id": "c"}, "answer": answer})
    with pytest.raises(llm.LlmError) as exc:
        await mentis.ask("https://mentis.test", "k", "customer", "Who is it?", httpx.MockTransport(server))
    assert exc.value.code == "mentis_bad_response"


@pytest.mark.parametrize("given", [3, True, {"a": 1}, "x"])
def test_a_list_given_as_something_else_does_not_end_the_investigation(given):
    offered = [{"key": "ALARM-1", "alarm_id": str(uuid.uuid4()), "ref": "12", "title": "T"}]
    chain = LinkedAlarms(offered, True).chain({"alarms": given})
    assert chain["alarms"] == [] and chain["offered"] == [offered[0]["alarm_id"]]
    assert verdict_check.judge_issues({"about_main_alarm": True, "unsupported": given}) == ([], [])
