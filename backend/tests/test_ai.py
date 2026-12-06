"""AI analysis: settings on three levels, providers, the analysis engine (with the simulator's emulations),
pseudonymization, automatic analysis, usage; System status of the platform."""

import json
import uuid

import httpx
from simulator import assistants

from app.ai import engine, runs
from app.ai.privacy import Pseudonymizer
from app.core.db import session_scope
from app.core.heartbeat import beat
from app.core.redis import get_redis
from tests.conftest import make_alarm, make_connector, make_organization, make_tenant, make_user, owner_conn, sign_in
from tests.test_alarms import browser

CUSTOMER = "11111111-1111-4111-8111-111111111111"


class Fakes(httpx.AsyncBaseTransport):
    """The simulator's language model emulation, and a Mentis answering on one customer. Records what was sent."""

    def __init__(self):
        self.llm = httpx.ASGITransport(app=_sim_app())
        self.sent: list[dict] = []
        self.mentis_questions: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/chat/completions"):
            self.sent.append(json.loads(request.content))
            sim = httpx.Request("POST", "http://sim/_sim/llm/v1/chat/completions", content=request.content,
                                headers={"content-type": "application/json"})
            resp = await self.llm.handle_async_request(sim)
            await resp.aread()
            return httpx.Response(resp.status_code, content=resp.content, headers={"content-type": "application/json"})
        if path.endswith("/api/v1/me"):
            return httpx.Response(200, json={"name": "nexum", "kind": "tenant", "scopes": ["chat:ask"],
                                             "expires_at": "2099-01-01T00:00:00Z", "customers": []})
        if path.endswith("/api/v1/chats"):
            body = json.loads(request.content)
            assert body["customer_id"] == CUSTOMER
            self.mentis_questions.append(body["question"])
            return httpx.Response(202, json={"chat": {"id": "c1"}, "question": {}, "answer": {"id": "m1", "status": "pending"}})
        if path.endswith("/chats/c1/messages/m1"):
            return httpx.Response(200, json={"id": "m1", "status": "ok", "content": "Procedure: call the IT contact [1].",
                                             "citations": [{"n": 1, "document": "Playbook.pdf", "page": "3",
                                                            "text": "Call the IT contact on duty."}]})
        return httpx.Response(404)


def _sim_app():
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(assistants.router)
    return app


def world():
    tid = make_tenant("Acme SOC")
    bo = make_organization(tid, "Banca Orizzonte")
    k = make_connector(tid, bo, "BO-PROD")
    make_user("admin@acme.test", "tenant_admin", tid)
    make_user("lead@acme.test", "soc_lead", tid)
    make_user("root@nexum.test", "super_admin")
    alarm = make_alarm(tid, bo, k, "Sign-in of a.ferri from an unusual country", "high", minutes_ago=2)
    with owner_conn() as c:
        for typ, value in (("account", "a.ferri@bancaorizzonte.it"), ("host", "BO-WS-0114"), ("ip", "10.10.4.7"),
                           ("ip", "185.220.101.4")):
            c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)",
                      (tid, alarm, typ, value))
    return dict(tid=tid, bo=bo, k=k, alarm=alarm)


async def _provider(admin) -> str:
    r = await admin.post("/api/v1/ai/providers", json={"name": "Local vLLM", "kind": "openai_compatible",
                                                       "model": "qwen", "endpoint": "http://llm.local/v1"})
    assert r.status_code == 201, r.text
    assert "api_key" not in r.json()
    return r.json()["id"]


async def test_settings_inherit_customize_and_enforced_rules(client):
    w = world()
    await sign_in(client, "root@nexum.test")
    p = (await client.get("/api/v1/platform/ai")).json()
    r = await client.patch("/api/v1/platform/ai", json={"version": p["version"], "sections": {
        "enforced": {"pseudonymize": True, "no_raw_logs": True, "max_analyses_per_hour": 50, "max_tokens_per_day": 1000000},
        "limits": {"analyses_per_hour": 40, "tokens_per_day": 900000}}})
    assert r.status_code == 200, r.text

    async with browser() as admin:
        await sign_in(admin, "admin@acme.test")
        t = (await admin.get("/api/v1/ai/settings")).json()
        assert t["source"]["limits"] == "platform" and t["effective"]["limits"]["analyses_per_hour"] == 40
        # Above the platform maximum, or relaxing an enforced rule: refused.
        r = await admin.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
            "limits": {"analyses_per_hour": 80, "tokens_per_day": 1000}}})
        assert r.status_code == 422 and r.json()["error"]["code"] == "ai_limit_above_platform"
        r = await admin.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
            "data": {"pseudonymize": False, "raw_logs": False, "exclude_llm": False}}})
        assert r.status_code == 422 and r.json()["error"]["code"] == "ai_rule_enforced"
        pid = await _provider(admin)
        t = (await admin.patch("/api/v1/ai/settings", json={"version": t["version"], "mentis_key": "secret-key", "sections": {
            "mode": {"mode": "hybrid"}, "provider": {"provider_id": pid}, "mentis": {"url": "https://mentis.test"},
            "limits": {"analyses_per_hour": 20, "tokens_per_day": 1000}}})).json()
        assert t["source"]["mode"] == "tenant" and t["mentis_key_set"] and "secret-key" not in json.dumps(t)
        # Organization: its own mode; restoring a section brings back the tenant value.
        o = (await admin.get(f"/api/v1/organizations/{w['bo']}/ai")).json()
        assert o["effective"]["mode"]["mode"] == "hybrid" and o["source"]["mode"] == "tenant"
        assert any(x["id"] == pid for x in o["providers"])
        o = (await admin.patch(f"/api/v1/organizations/{w['bo']}/ai", json={"version": o["version"], "sections": {
            "mode": {"mode": "llm"}, "knowledge_base": {"customer_id": CUSTOMER, "name": "Banca"}}})).json()
        assert o["effective"]["mode"]["mode"] == "llm" and o["source"]["mode"] == "organization"
        o = (await admin.patch(f"/api/v1/organizations/{w['bo']}/ai",
                               json={"version": o["version"], "sections": {"mode": None}})).json()
        assert o["source"]["mode"] == "tenant"
        stale = await admin.patch(f"/api/v1/organizations/{w['bo']}/ai", json={"version": 1, "sections": {"mode": None}})
        assert stale.status_code == 409
    async with browser() as lead:
        await sign_in(lead, "lead@acme.test")
        assert (await lead.get("/api/v1/ai/settings")).status_code == 403
    with owner_conn() as c:
        actions = [r[0] for r in c.execute("SELECT action FROM audit_log WHERE action LIKE 'ai.%' ORDER BY id")]
    assert actions.count("ai.settings.updated") == 4 and "ai.provider.created" in actions


def test_pseudonymizer_hides_internal_entities_and_restores_them():
    p = Pseudonymizer(True)
    p.register("account", "a.ferri@bancaorizzonte.it")
    p.register("host", "BO-WS-0114.corp.local")
    p.register("ip", "10.10.4.7")
    p.register("ip", "185.220.101.4")  # public: kept
    sent = p.apply({"t": "a.ferri signed in on BO-WS-0114 from 10.10.4.7 and 185.220.101.4"})
    assert sent == {"t": "user-1 signed in on host-1 from ip-1 and 185.220.101.4"}
    assert p.restore("Isolate host-1, reset user-1") == "Isolate BO-WS-0114.corp.local, reset a.ferri@bancaorizzonte.it"


async def test_hybrid_analysis_end_to_end(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "mentis_key": "k", "sections": {
        "mode": {"mode": "hybrid"}, "provider": {"provider_id": pid}, "mentis": {"url": "https://mentis.test"}}})
    o = (await client.get(f"/api/v1/organizations/{w['bo']}/ai")).json()
    await client.patch(f"/api/v1/organizations/{w['bo']}/ai", json={"version": o["version"], "sections": {
        "knowledge_base": {"customer_id": CUSTOMER, "name": "Banca Orizzonte"}}})

    r = await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs")
    assert r.status_code == 201 and r.json()["status"] == "queued"
    again = await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs")
    assert again.status_code == 409 and again.json()["error"]["code"] == "ai_analysis_running"

    fakes = Fakes()
    status = await engine.run_analysis(uuid.UUID(r.json()["id"]), transport=fakes)
    assert status == "succeeded"
    run = (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()[0]
    res = run["result"]
    assert run["status"] == "succeeded" and res["mode"] == "hybrid"
    assert res["proposed_outcome"] == "true_positive_malicious" and 0 < res["confidence"] <= 1
    assert [s["tool"] for s in res["steps"]] == ["related_alarms", "organization_context"]
    assert "a.ferri@bancaorizzonte.it" in res["hypothesis"]  # restored for the analyst
    # Nothing internal reached the model; the public IP did.
    sent = json.dumps(fakes.sent)
    assert "a.ferri" not in sent and "BO-WS-0114" not in sent and "10.10.4.7" not in sent and "user-1" in sent
    assert "185.220.101.4" in sent
    # Mentis is internal: it receives the real names, which its procedures and inventory use.
    assert fakes.mentis_questions and "a.ferri@bancaorizzonte.it" in fakes.mentis_questions[0]
    journal = (await client.get(f"/api/v1/alarms/{w['alarm']}/journal")).json()
    assert journal[0]["details"]["event"] == "ai_analysis" and journal[0]["author_label"] == "AI"
    with owner_conn() as c:
        calls = c.execute("SELECT service, outcome, input_tokens > 0 FROM ai_requests ORDER BY id").fetchall()
    assert [x[0] for x in calls] == ["llm", "llm", "mentis", "llm"] and all(x[1] == "succeeded" for x in calls)
    usage = (await client.get("/api/v1/ai/usage")).json()["services"]
    assert {u["kind"] for u in usage} == {"llm", "mentis"}
    assert next(u for u in usage if u["kind"] == "llm")["requests_24h"] == 3


async def test_mentis_mode_and_exclusion(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "mentis_key": "k", "sections": {
        "mentis": {"url": "https://mentis.test"}}})
    o = (await client.get(f"/api/v1/organizations/{w['bo']}/ai")).json()
    # Excluded from the language model: the analysis runs on Mentis only.
    await client.patch(f"/api/v1/organizations/{w['bo']}/ai", json={"version": o["version"], "sections": {
        "knowledge_base": {"customer_id": CUSTOMER}, "data": {"pseudonymize": True, "raw_logs": False, "exclude_llm": True}}})
    run = (await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()
    fakes = Fakes()
    assert await engine.run_analysis(uuid.UUID(run["id"]), transport=fakes) == "succeeded"
    res = (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()[0]["result"]
    assert res["mode"] == "mentis" and "excluded_from_llm" in res["notes"] and res["proposed_outcome"] is None
    assert res["evidence"][0]["finding"].startswith("[1] Playbook.pdf") and not fakes.sent


async def test_no_provider_fails_with_a_reason(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    run = (await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()
    assert await engine.run_analysis(uuid.UUID(run["id"])) == "failed"
    r = (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()[0]
    assert r["error_code"] == "no_provider"


async def test_automatic_analysis_is_queued_from_the_threshold(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "critical", "max_iterations": 4}}})
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["queued"] == 0  # the alarm is high, below critical
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "high", "max_iterations": 4}}})
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["queued"] == 1
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["queued"] == 0  # once per alarm
    r = (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()
    assert r[0]["trigger"] == "automatic" and r[0]["status"] == "queued"
    assert await get_redis().xlen("ingest.jobs") == 1


async def test_platform_status_shows_components_and_instances(client):
    world()
    await beat(get_redis(), "worker", "w-1", concurrency=4, running=0)
    await beat(get_redis(), "scheduler", "s-1", leader=True)
    await sign_in(client, "root@nexum.test")
    d = (await client.get("/api/v1/platform/status")).json()
    comps = {c["name"]: c["status"] for c in d["components"]}
    assert comps == {"database": "ok", "redis": "ok", "worker": "ok", "scheduler": "ok"}
    assert {i["service"] for i in d["instances"]} == {"worker", "scheduler"}
    assert d["tenants"][0]["sources"] == 1
    async with browser() as admin:
        await sign_in(admin, "admin@acme.test")
        assert (await admin.get("/api/v1/platform/status")).status_code == 403


async def test_organization_page_respects_scope(client):
    w = world()
    other = make_organization(w["tid"], "Energia Nord")
    ana = make_user("ana@acme.test", "analyst", w["tid"])
    with owner_conn() as c:
        c.execute("INSERT INTO user_organizations (user_id, organization_id, tenant_id) VALUES (%s,%s,%s)",
                  (ana, w["bo"], w["tid"]))
    await sign_in(client, "ana@acme.test")
    assert (await client.get(f"/api/v1/organizations/{w['bo']}")).status_code == 200
    assert (await client.get(f"/api/v1/organizations/{other}")).status_code == 404
