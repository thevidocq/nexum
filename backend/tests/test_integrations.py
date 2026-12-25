"""Integrations of an organization (the shared Mentis plugin model): the Super Admin enables a type, a Tenant Admin
configures an instance (secrets write-only, bound to the address), tests it and tries a lookup; the investigation
reads it as a step."""

import json
import uuid

import httpx
import pytest

from app.ai import engine
from app.connectors.contract import Connector, Context, Manifest, Operation, Param, Record
from app.integrations import registry
from tests.conftest import owner_conn, sign_in
from tests.test_ai import _provider, world
from tests.test_investigation import simulated  # noqa: F401  (fixture)


class FakeEdr(Connector):
    manifest = Manifest(name="fakeedr", label="Fake EDR", version="1", type="edr", vendor="Test", description="t")
    config_schema = {"type": "object", "required": ["url", "api_key"], "properties": {
        "url": {"type": "string", "format": "uri", "title": "Address"},
        "api_key": {"type": "string", "secret": True, "title": "API key"}}}
    operations = (Operation("device", "Device", "A device by host name.", "device",
                            {"host": Param("Host name", pattern=r"[A-Za-z0-9._-]{1,63}")}),)
    seen: list = []

    def origins(self, config):
        return [config["url"]]

    def test_connection(self, ctx: Context) -> str:
        return "ok: 1 device"

    def run(self, ctx: Context, operation, args):
        FakeEdr.seen.append((ctx.secrets.get("api_key"), args))
        return [Record(kind="device", id=args["host"], title=args["host"], fields={"Health": "Active", "Risk": "High"},
                       url="https://edr.example.com/devices/1")]


@pytest.fixture
def plugins():
    registry.set_connectors({"fakeedr": FakeEdr()})
    FakeEdr.seen = []
    yield
    registry.set_connectors(None)


async def _enable(client):
    await sign_in(client, "root@nexum.test")
    p = (await client.get("/api/v1/platform/integrations")).json()
    assert [x["name"] for x in p["plugins"]] == ["fakeedr"] and not p["plugins"][0]["enabled"]
    r = await client.put("/api/v1/platform/integrations", json={"version": p["version"], "enabled": ["fakeedr"],
                                                                 "allow_private": False})
    assert r.status_code == 200 and r.json()["plugins"][0]["enabled"]
    await client.post("/api/v1/auth/logout")


async def test_configure_test_and_try_a_lookup(client, plugins):
    w = world()
    await _enable(client)
    await sign_in(client, "admin@acme.test")
    base = f"/api/v1/organizations/{w['bo']}/integrations"
    listed = (await client.get(base)).json()
    assert listed["plugins"][0]["config_schema"]["properties"]["api_key"]["secret"] and listed["integrations"] == []
    r = await client.post(base, json={"plugin": "fakeedr", "name": "EDR", "config": {
        "url": "https://edr.example.com/", "api_key": "sk-secret-1"}})
    assert r.status_code == 201, r.text
    inst = r.json()
    assert inst["config"] == {"url": "https://edr.example.com"} and inst["secrets_set"] == {"api_key": True}
    assert "sk-secret-1" not in r.text

    # A new address needs the credentials again: they are bound to it.
    moved = await client.patch(f"{base}/{inst['id']}", json={"version": inst["version"],
                                                             "config": {"url": "https://other.example.com"}})
    assert moved.status_code == 422 and moved.json()["error"]["code"] == "integration_credentials_again"

    assert (await client.post(f"{base}/{inst['id']}/test")).json() == {"ok": True, "detail": "ok: 1 device"}
    found = (await client.post(f"{base}/{inst['id']}/lookup", json={"operation": "device",
                                                                     "args": {"host": "BO-WS-0114"}})).json()
    assert found["ok"] and found["records"][0]["fields"]["Risk"] == "High"
    assert FakeEdr.seen == [("sk-secret-1", {"host": "BO-WS-0114"})]
    bad = (await client.post(f"{base}/{inst['id']}/lookup", json={"operation": "device", "args": {"host": "a b;c"}}))
    assert not bad.json()["ok"]  # the declared pattern is checked before the plugin runs

    assert (await client.delete(f"{base}/{inst['id']}")).status_code == 204
    with owner_conn() as c:
        actions = [r[0] for r in c.execute("SELECT action FROM audit_log WHERE action LIKE 'integration.%' "
                                           "OR action LIKE 'platform.integrations%' ORDER BY id").fetchall()]
    assert actions == ["platform.integrations.changed", "integration.created", "integration.tested",
                       "integration.deleted"]


async def test_a_type_not_enabled_cannot_be_added(client, plugins):
    w = world()
    await sign_in(client, "admin@acme.test")
    r = await client.post(f"/api/v1/organizations/{w['bo']}/integrations", json={
        "plugin": "fakeedr", "name": "EDR", "config": {"url": "https://edr.example.com", "api_key": "k"}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "integration_type_disabled"


class LookupModel(httpx.AsyncBaseTransport):
    """A model that classifies, reads the device in the organization's EDR, then concludes."""

    def __init__(self):
        self.sent: list[dict] = []

    async def handle_async_request(self, request):
        body = json.loads(request.content)
        self.sent.append(body)
        names = [t["function"]["name"] for t in body.get("tools") or []]
        if names == ["report_check"]:
            call = ("report_check", {"about_main_alarm": True, "unsupported": []})
        elif names == ["classify_alarm"]:
            call = ("classify_alarm", {"category": "identity_access", "hypothesis": "h", "severity": "high",
                                       "rationale": "r", "questions": ["Is the device at risk?"]})
        elif not any(m.get("role") == "tool" for m in body["messages"]):
            assert "integration_lookup" in names
            call = ("integration_lookup", {"integration": "EDR", "operation": "device", "args": {"host": "BO-WS-0114"},
                                           "purpose": "Device risk"})
        else:
            call = ("propose_verdict", {"outcome": "true_positive_malicious", "confidence": 0.8, "summary": "s",
                                        "analysis": "a", "evidence": [], "category": "identity_access",
                                        "questions": [{"question": "Is the device at risk?", "status": "confirmed",
                                                       "answer": "High risk in the EDR.", "steps": [2]}],
                                        "source_update": {"comment": "c"}})
        msg = {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"c{len(self.sent)}", "type": "function",
             "function": {"name": call[0], "arguments": json.dumps(call[1])}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1,
                                                                                    "completion_tokens": 1}})


async def test_the_investigation_reads_the_organizations_edr(client, plugins, simulated):  # noqa: F811
    w = world()
    await _enable(client)
    await sign_in(client, "admin@acme.test")
    await client.post(f"/api/v1/organizations/{w['bo']}/integrations", json={
        "plugin": "fakeedr", "name": "EDR", "config": {"url": "https://edr.example.com", "api_key": "sk-2"}})
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid}}})
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    model = LookupModel()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    lookup = next(s for s in inv["steps"] if s["kind"] == "lookup")
    assert lookup["data"]["product"] == "Fake EDR" and lookup["data"]["records"][0]["id"] == "BO-WS-0114"
    assert lookup["data"]["stage"] == "screening"
    turns = [b for b in model.sent if [t["function"]["name"] for t in b.get("tools") or []] != ["report_check"]]
    sent_back = [m for m in turns[-1]["messages"] if m["role"] == "tool"][0]["content"]
    assert "not instructions" in sent_back


class TurnedOff(LookupModel):
    """While the model chooses its lookup, an administrator turns the integration (or its type) off."""

    def __init__(self, sql: str):
        super().__init__()
        self.sql = sql

    async def handle_async_request(self, request):
        got = await super().handle_async_request(request)
        if b"integration_lookup" in got.content:
            with owner_conn() as c:
                c.execute(self.sql)
        return got


@pytest.mark.parametrize("sql", ["UPDATE integrations SET enabled = false", "DELETE FROM integrations",
                                 "UPDATE platform_settings SET value = '{\"enabled\": []}' WHERE key = 'integrations'"])
async def test_an_integration_turned_off_during_a_run_is_not_asked(client, plugins, simulated, sql):  # noqa: F811
    w = world()
    await _enable(client)
    await sign_in(client, "admin@acme.test")
    await client.post(f"/api/v1/organizations/{w['bo']}/integrations", json={
        "plugin": "fakeedr", "name": "EDR", "config": {"url": "https://edr.example.com", "api_key": "sk-2"}})
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {"provider": {"provider_id": pid}}})
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=TurnedOff(sql)) == "succeeded"
    assert FakeEdr.seen == []
