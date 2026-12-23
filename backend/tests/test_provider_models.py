"""Language model providers: the models a key can call are read from the provider; a wrong model is named as such."""

import json

import httpx

from app.ai import llm
from tests.conftest import make_tenant, make_user, sign_in


def _anthropic(request: httpx.Request) -> httpx.Response:
    assert request.headers["x-api-key"] == "sk-test"
    if request.url.path == "/v1/models" and "after_id" not in request.url.params:
        return httpx.Response(200, json={"data": [{"id": "claude-sonnet-5-5", "display_name": "Claude Sonnet 5.5"}],
                                         "has_more": True, "last_id": "claude-sonnet-5-5"})
    if request.url.path == "/v1/models":
        return httpx.Response(200, json={"data": [{"id": "claude-haiku-5-5", "display_name": "Claude Haiku 5.5"}],
                                         "has_more": False})
    return httpx.Response(404, json={"type": "error", "error": {"type": "not_found_error", "message": "model: Haiku"}})


async def test_anthropic_models_are_read_page_by_page():
    found = await llm.list_models("anthropic", None, "sk-test", transport=httpx.MockTransport(_anthropic))
    assert [(m.id, m.label) for m in found] == [("claude-sonnet-5-5", "Claude Sonnet 5.5"),
                                                ("claude-haiku-5-5", "Claude Haiku 5.5")]


async def test_openai_list_keeps_chat_models_only():
    def openai(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "gpt-4.1"}, {"id": "text-embedding-3-large"},
                                                  {"id": "whisper-1"}, {"id": "gpt-4.1-mini"}]})
    found = await llm.list_models("openai", None, "sk", transport=httpx.MockTransport(openai))
    assert [m.id for m in found] == ["gpt-4.1-mini", "gpt-4.1"]


async def test_unknown_model_has_its_own_error_code():
    p = llm.ProviderAccess(None, "x", "anthropic", "Haiku", None, None, 128000, "sk-test")  # type: ignore[arg-type]
    try:
        await llm.chat(p, [{"role": "user", "content": "hi"}], [], transport=httpx.MockTransport(_anthropic))
    except llm.LlmError as exc:
        assert exc.code == "llm_model_not_found"
    else:
        raise AssertionError("expected an error")


async def test_models_route_uses_the_typed_or_stored_key(client, monkeypatch):
    tid = make_tenant("Acme SOC")
    make_user("admin@acme.test", "tenant_admin", tid)
    await sign_in(client, "admin@acme.test")
    seen: list[tuple] = []

    async def fake(kind, endpoint, key, api_version=None, **_):
        seen.append((kind, endpoint, key))
        return [llm.Model("claude-sonnet-5-5", "Claude Sonnet 5.5", 1000000)]
    monkeypatch.setattr(llm, "list_models", fake)

    kinds = (await client.get("/api/v1/ai/provider-kinds")).json()
    assert {k["kind"]: k["default_endpoint"] for k in kinds}["anthropic"] == "https://api.anthropic.com/v1"

    r = await client.post("/api/v1/ai/providers/models", json={"kind": "anthropic", "api_key": "sk-typed"})
    assert r.json() == {"ok": True, "models": [{"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5",
                                                         "context_window": 1000000}],
                        "error_code": None, "message": None}
    p = (await client.post("/api/v1/ai/providers", json={"name": "Claude", "kind": "anthropic", "model": "Haiku",
                                                          "api_key": "sk-stored"})).json()
    await client.post("/api/v1/ai/providers/models", json={"kind": "anthropic", "provider_id": p["id"]})
    assert [s[2] for s in seen] == ["sk-typed", "sk-stored"]

    # The test names a model that the key does not offer.
    async def refuses(*_, **__):
        raise llm.LlmError("llm_model_not_found", "HTTP 404")
    monkeypatch.setattr(llm, "chat", refuses)
    t = (await client.post(f"/api/v1/ai/providers/{p['id']}/test")).json()
    assert t["ok"] is False and t["error_code"] == "llm_model_not_found"

    async def answers(*_, **__):
        return llm.Reply("OK")
    monkeypatch.setattr(llm, "chat", answers)  # a model its list leaves out: the model itself is asked
    t = (await client.post(f"/api/v1/ai/providers/{p['id']}/test")).json()
    assert t["ok"] is True


async def test_no_credit_has_its_own_error_code():
    def broke(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"type": "error", "error": {"type": "invalid_request_error",
                              "message": "Your credit balance is too low to access the Anthropic API."}})
    p = llm.ProviderAccess(None, "x", "anthropic", "claude-haiku-4-5", None, None, 128000, "sk")  # type: ignore[arg-type]
    try:
        await llm.chat(p, [{"role": "user", "content": "hi"}], [], transport=httpx.MockTransport(broke))
    except llm.LlmError as exc:
        assert exc.code == "llm_no_credit"
    else:
        raise AssertionError("expected an error")


async def test_anthropic_caches_the_instructions_and_the_conversation():
    """Prompt caching: the system prompt and the last block carry a cache breakpoint; cached input is counted."""
    sent: list[dict] = []

    def anthropic(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"content": [{"type": "text", "text": "ok"}], "usage": {
            "input_tokens": 10, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 900, "output_tokens": 5}})
    p = llm.ProviderAccess(None, "x", "anthropic", "claude", None, None, 200000, "sk-test")  # type: ignore[arg-type]
    reply = await llm.chat(p, [{"role": "system", "content": "rules"}, {"role": "user", "content": "alarm"}], [],
                           transport=httpx.MockTransport(anthropic))
    body = sent[0]
    assert body["system"] == [{"type": "text", "text": "rules", "cache_control": {"type": "ephemeral"}}]
    assert body["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    assert reply.input_tokens == 1010 and reply.cached_tokens == 900


async def test_the_source_says_why_it_refused_a_query():
    from app.connectors.http import ConnectorError, SourceHttp

    def source(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": "BadArgumentError", "message": "The query is invalid.",
                                                   "innererror": {"message": "Failed to resolve column 'MfaDetail'"}}})
    http = SourceHttp(httpx.AsyncClient(transport=httpx.MockTransport(source)))
    try:
        await http.post_json("https://api.loganalytics.io/v1/query", operation="query", json={})
    except ConnectorError as exc:
        assert "Failed to resolve column 'MfaDetail'" in str(exc) and exc.code == "invalid_response"
    else:
        raise AssertionError("expected an error")


async def test_a_reply_cut_at_the_length_limit_says_so():
    def anthropic(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"content": [{"type": "text", "text": "…"}], "stop_reason": "max_tokens",
                                         "usage": {"input_tokens": 1, "output_tokens": 8000}})

    def openai(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "…"}, "finish_reason": "length"}],
                                         "usage": {"prompt_tokens": 1, "completion_tokens": 8000}})
    a = llm.ProviderAccess(None, "x", "anthropic", "claude", None, None, 200000, "k")  # type: ignore[arg-type]
    o = llm.ProviderAccess(None, "x", "openai", "gpt", None, None, 200000, "k")  # type: ignore[arg-type]
    assert (await llm.chat(a, [{"role": "user", "content": "x"}], [], max_tokens=8000,
                           transport=httpx.MockTransport(anthropic))).truncated
    assert (await llm.chat(o, [{"role": "user", "content": "x"}], [], transport=httpx.MockTransport(openai))).truncated


async def test_the_context_window_is_read_from_the_model_list():
    def vllm(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "gpt-oss-120b", "max_model_len": 131072}, {"id": "other"}]})
    found = await llm.list_models("openai_compatible", "http://vllm:8000/v1", None, transport=httpx.MockTransport(vllm))
    assert {m.id: m.context_window for m in found} == {"gpt-oss-120b": 131072, "other": None}


async def test_ollama_says_the_context_set_on_the_model_or_its_maximum():
    def ollama(parameters: str):
        def answer(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/api/show" and json.loads(request.content) == {"model": "qwen3.5:9b"}
            return httpx.Response(200, json={"parameters": parameters, "model_info": {"qwen35.context_length": 262144}})
        return httpx.MockTransport(answer)
    set_on_model = await llm.model_limits("http://ollama:11434/v1", "qwen3.5:9b", transport=ollama("num_ctx 24576\n"))
    assert set_on_model == {"context_window": 24576, "source": "ollama"}
    maximum = await llm.model_limits("http://ollama:11434/v1", "qwen3.5:9b", transport=ollama("temperature 0.6"))
    assert maximum == {"context_window": 262144, "source": "ollama_max"}
    silent = httpx.MockTransport(lambda r: httpx.Response(404))
    assert await llm.model_limits("http://vllm:8000/v1", "qwen3.5:9b", transport=silent) == {}
