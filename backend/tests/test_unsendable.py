"""Addresses and keys typed wrong, which no request can carry."""

import pytest

from app.ai import llm, mentis
from app.connectors.http import ConnectorError, SourceHttp, new_client
from tests.conftest import make_tenant, make_user, sign_in


async def test_an_address_or_a_key_that_cannot_be_sent_is_an_answer(client):
    """A letter in the port, a key pasted with a character no header can have: said where it was typed."""
    make_user("admin@acme.test", "tenant_admin", make_tenant("Acme"), mfa_required=False)
    await sign_in(client, "admin@acme.test")
    for address in ("http://10.0.0.5:11434x/v1", "http://"):
        provider = {"name": "Local", "kind": "openai_compatible", "model": "m", "endpoint": address}
        r = await client.post("/api/v1/ai/providers", json=provider)
        assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "endpoint"
        r = await client.patch("/api/v1/ai/settings", json={"version": 0, "sections": {"mentis": {"url": address}}})
        assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "url"
        for path in ("models", "model-limits"):
            r = await client.post(f"/api/v1/ai/providers/{path}", json=provider)
            assert r.status_code == 200, r.text
    r = await client.post("/api/v1/ai/mentis/test", json={"url": "http://10.0.0.5:80", "key": "key…"})
    assert r.json()["error_code"] == "mentis_unreachable"
    with pytest.raises(llm.LlmError):
        await mentis.me("http://10.0.0.5:8x", "k")
    source = new_client()
    with pytest.raises(ConnectorError) as refused:
        await SourceHttp(client=source).request("GET", "https://10.0.0.5", operation="test",
                                                headers={"authorization": "Bearer key…"})
    await source.aclose()
    assert refused.value.code == "configuration"
