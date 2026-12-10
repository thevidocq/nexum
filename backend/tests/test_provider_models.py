"""Language model providers: the models a key can call are read from the provider; a wrong model is named as such."""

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
        return [llm.Model("claude-sonnet-5-5", "Claude Sonnet 5.5")]
    monkeypatch.setattr(llm, "list_models", fake)

    kinds = (await client.get("/api/v1/ai/provider-kinds")).json()
    assert {k["kind"]: k["default_endpoint"] for k in kinds}["anthropic"] == "https://api.anthropic.com/v1"

    r = await client.post("/api/v1/ai/providers/models", json={"kind": "anthropic", "api_key": "sk-typed"})
    assert r.json() == {"ok": True, "models": [{"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5"}],
                        "error_code": None, "message": None}
    p = (await client.post("/api/v1/ai/providers", json={"name": "Claude", "kind": "anthropic", "model": "Haiku",
                                                          "api_key": "sk-stored"})).json()
    await client.post("/api/v1/ai/providers/models", json={"kind": "anthropic", "provider_id": p["id"]})
    assert [s[2] for s in seen] == ["sk-typed", "sk-stored"]

    # The test names a model the key does not offer before calling it.
    t = (await client.post(f"/api/v1/ai/providers/{p['id']}/test")).json()
    assert t["ok"] is False and t["error_code"] == "llm_model_not_found"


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
