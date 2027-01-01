"""Model replies are streamed, so no proxy closes a long silent request; a proxy's error page is reduced to its
title; a server or connection error is asked again once."""
import json
import uuid

import httpx
import pytest

from app.ai import engine, llm
from app.ai.providers import ProviderAccess
from app.models import AiRun


def sse(events: list) -> httpx.Response:
    body = "".join(f"data: {json.dumps(e) if not isinstance(e, str) else e}\n\n" for e in events)
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def provider(kind: str = "openai_compatible") -> ProviderAccess:
    return ProviderAccess(uuid.uuid4(), "Local", kind, "qwen3.5:9b", "http://ollama:11434/v1", None, 24576, None)


async def test_an_openai_style_stream_is_joined_tool_calls_included():
    def server(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["stream"] is True and body["stream_options"] == {"include_usage": True}
        return sse([
            {"choices": [{"index": 0, "delta": {"content": "Checking "}}]},
            {"choices": [{"index": 0, "delta": {"content": "sign-ins.", "tool_calls": [
                {"index": 0, "id": "call_1", "function": {"name": "query_source", "arguments": "{\"query\": "}}]}}]},
            {"choices": [{"index": 0, "delta": {"tool_calls": [
                {"index": 0, "function": {"arguments": "\"SigninLogs | take 5\"}"}}]}, "finish_reason": "tool_calls"}]},
            {"choices": [], "usage": {"prompt_tokens": 1200, "completion_tokens": 40}},
            "[DONE]"])
    reply = await llm.chat(provider(), [{"role": "user", "content": "hi"}], [], transport=httpx.MockTransport(server))
    assert reply.text == "Checking sign-ins."
    assert reply.tool_calls == [{"id": "call_1", "name": "query_source", "arguments": {"query": "SigninLogs | take 5"}}]
    assert (reply.input_tokens, reply.output_tokens, reply.truncated) == (1200, 40, False)


async def test_an_anthropic_stream_is_joined():
    def server(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["stream"] is True
        return sse([
            {"type": "message_start", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": 90}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Done."}},
            {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "t1",
                                                                          "name": "propose_verdict", "input": {}}},
            {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": "{\"outcome\""}},
            {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": ": \"benign\"}"}},
            {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 25}},
            {"type": "message_stop"}])
    p = ProviderAccess(uuid.uuid4(), "Claude", "anthropic", "claude-sonnet-5-5", None, None, 200000, "sk")
    reply = await llm.chat(p, [{"role": "user", "content": "hi"}], [], transport=httpx.MockTransport(server))
    assert reply.text == "Done." and reply.tool_calls == [{"id": "t1", "name": "propose_verdict",
                                                           "arguments": {"outcome": "benign"}}]
    assert (reply.input_tokens, reply.cached_tokens, reply.output_tokens) == (100, 90, 25)


async def test_an_error_in_the_stream_is_a_provider_error():
    server = httpx.MockTransport(lambda r: sse([{"type": "error", "error": {"type": "overloaded_error",
                                                                             "message": "Overloaded"}}]))
    with pytest.raises(llm.LlmError) as exc:
        await llm.chat(provider(), [{"role": "user", "content": "hi"}], [], transport=server)
    assert exc.value.code == "llm_unavailable" and "Overloaded" in str(exc.value)


async def test_a_proxys_error_page_is_reduced_to_its_title():
    page = ("<!DOCTYPE html>\n<!--[if lt IE 7]> <html class=\"no-js ie6 oldie\" lang=\"en-US\"> <![endif]-->\n"
            "<html><head><title>ollm.thevidocq.com | 504: Gateway time-out</title></head><body>…</body></html>")
    server = httpx.MockTransport(lambda r: httpx.Response(504, text=page, headers={"content-type": "text/html"}))
    with pytest.raises(llm.LlmError) as exc:
        await llm.chat(provider(), [{"role": "user", "content": "hi"}], [], transport=server)
    assert exc.value.code == "llm_unavailable"
    assert str(exc.value) == "HTTP 504: HTML page: ollm.thevidocq.com | 504: Gateway time-out"


async def test_a_silent_model_is_asked_again_each_time_with_more_patience(monkeypatch):
    """A timeout, a dropped connection and a 5xx are all passing: the turn is given up only after every attempt."""
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    patience: list[float] = []
    answers = ["silent", "silent", "dropped", "ok"]

    def server(request: httpx.Request) -> httpx.Response:
        patience.append(request.extensions["timeout"]["read"])
        what = answers[len(patience) - 1] if len(patience) <= len(answers) else "silent"
        if what == "silent":
            raise httpx.ReadTimeout("silent", request=request)
        if what == "dropped":
            raise httpx.RemoteProtocolError("dropped", request=request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {}})
    runner = engine.Runner(AiRun(id=uuid.uuid4(), tenant_id=uuid.uuid4()), transport=httpx.MockTransport(server))

    async def no_log(*a, **k): return None
    monkeypatch.setattr(runner, "log", no_log)
    assert (await runner._chat(provider(), [{"role": "user", "content": "hi"}], [])).text == "ok"
    assert patience == [120, 240, 300, 300]
    with pytest.raises(engine.AnalysisFailed) as exc:
        await runner._chat(provider(), [{"role": "user", "content": "hi"}], [])
    assert exc.value.code == "llm_timeout" and len(patience) == 4 + engine.MODEL_ATTEMPTS


async def test_a_server_error_is_asked_again(monkeypatch):
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    calls = []

    def server(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(502, text="Bad gateway")
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 5, "completion_tokens": 1}})
    runner = engine.Runner(AiRun(id=uuid.uuid4(), tenant_id=uuid.uuid4()), transport=httpx.MockTransport(server))

    async def no_log(*a, **k): return None
    monkeypatch.setattr(runner, "log", no_log)
    reply = await runner._chat(provider(), [{"role": "user", "content": "hi"}], [])
    assert reply.text == "ok" and len(calls) == 2

    calls.clear()
    always = engine.Runner(AiRun(id=uuid.uuid4(), tenant_id=uuid.uuid4()),
                           transport=httpx.MockTransport(lambda r: (calls.append(1), httpx.Response(503))[1]))
    monkeypatch.setattr(always, "log", no_log)
    with pytest.raises(engine.AnalysisFailed) as exc:
        await always._chat(provider(), [{"role": "user", "content": "hi"}], [])
    assert exc.value.code == "llm_unavailable" and len(calls) == engine.MODEL_ATTEMPTS


async def test_the_reasoning_setting_is_sent_as_reasoning_effort():
    seen = []

    def server(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content).get("reasoning_effort"))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})
    for reasoning in ("default", "off", "low"):
        p = ProviderAccess(uuid.uuid4(), "Local", "openai_compatible", "qwen3.5:9b", "http://ollama:11434/v1", None,
                           24576, None, reasoning)
        await llm.chat(p, [{"role": "user", "content": "hi"}], [], transport=httpx.MockTransport(server))
    assert seen == [None, "none", "low"]  # default sends nothing: the model's own behaviour


def test_arguments_sent_as_text_are_read_as_their_schema_says():
    """A small model sent the classification's questions as the JSON text of a list: shown one character a line."""
    from app.ai.tool_args import as_schema

    schema = {"type": "object", "properties": {
        "questions": {"type": "array", "items": {"type": "string"}},
        "evidence": {"type": "array", "items": {"type": "object", "properties": {
            "steps": {"type": "array", "items": {"type": "integer"}}}}},
        "summary": {"type": "string"}}}
    args = {"questions": '["Chi ha avviato la scansione?", "È autorizzata?"]',
            "evidence": '[{"text": "Scan", "steps": "[2, 3]"}]', "summary": "[not a list]"}
    out = as_schema(args, schema)
    assert out["questions"] == ["Chi ha avviato la scansione?", "È autorizzata?"]
    assert out["evidence"] == [{"text": "Scan", "steps": [2, 3]}]
    assert out["summary"] == "[not a list]"  # a string field stays as written
    assert as_schema({"questions": "- First?\n- Second?\n"}, schema)["questions"] == ["First?", "Second?"]
    assert as_schema('{"questions": ["A?"]}', schema) == {"questions": ["A?"]}
    assert as_schema({"questions": ["A?"]}, schema) == {"questions": ["A?"]}  # well-formed: unchanged
