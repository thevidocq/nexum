"""System status of the tenant: the stack as it serves the tenant, every model in use, no other tenant's data."""

from datetime import UTC, datetime, timedelta

from app.services.tenant_status import _activity
from tests.conftest import make_organization, make_tenant, owner_conn, sign_in
from tests.test_ai import _provider, world

H = {"X-Requested-With": "nexum"}


async def test_without_a_model_ai_is_off_unless_automatic_investigations_need_it(client):
    world()
    await sign_in(client, "admin@acme.test")
    r = await client.get("/api/v1/status")
    assert r.status_code == 200, r.text
    d = r.json()
    assert [c["name"] for c in d["platform"]] == ["api", "worker", "scheduler", "database", "redis", "queue"]
    assert [p["name"] for p in d["pipeline"]] == ["analyses", "grouping", "source_updates", "playbooks", "quarantine"]
    [llm] = [s for s in d["ai"] if s["kind"] == "llm"]
    assert llm["status"] == "off"  # a tenant that does not use AI is not degraded by it
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", headers=H, json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "low"}}})
    assert r.status_code == 200, r.text
    d = (await client.get("/api/v1/status")).json()
    [llm] = [s for s in d["ai"] if s["kind"] == "llm"]
    assert llm["status"] == "unconfigured" and d["overall"] in ("degraded", "failing")
    assert d["tokens"]["today"] == 0


async def test_every_model_in_use_is_listed_with_its_state(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", headers=H, json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid}}})
    assert r.status_code == 200, r.text
    with owner_conn() as c:
        c.execute("INSERT INTO ai_requests (tenant_id, service, provider_id, model, purpose, duration_ms, outcome, "
                  "input_tokens, output_tokens, created_at) VALUES "
                  "(%s, 'llm', %s, 'qwen', 'investigation', 1200, 'succeeded', 10, 5, now() - interval '5 minutes'),"
                  "(%s, 'llm', %s, 'qwen', 'investigation', 900, 'failed', 0, 0, now())",
                  (w["tid"], pid, w["tid"], pid))
        c.execute("UPDATE ai_requests SET error_code = 'timeout' WHERE outcome = 'failed'")
    d = (await client.get("/api/v1/status")).json()
    [row] = [s for s in d["ai"] if s["kind"] == "llm"]
    assert row["uses"] == ["default", "verdict_check"] and row["label"] == "Local vLLM · qwen"
    assert row["status"] == "failing" and row["last_error_code"] == "timeout"  # its latest request failed
    assert row["requests_24h"] == 2 and row["errors_24h"] == 1
    for ago, state in ((10, "errors"), (90, "ok")):  # it answered again since: operational an hour after the error
        with owner_conn() as c:
            c.execute("UPDATE ai_requests SET created_at = now() - make_interval(mins => %s) WHERE outcome = 'failed' "
                      "AND tenant_id = %s", (ago, w["tid"]))
        [row] = [s for s in (await client.get("/api/v1/status")).json()["ai"] if s["kind"] == "llm"]
        assert (row["status"], row["errors_24h"]) == (state, 1)


def test_a_queue_that_moves_is_not_late():
    now = datetime.now(UTC)
    assert _activity("analyses", now, now - timedelta(hours=2), 0)["status"] == "failing"
    assert _activity("analyses", now, now - timedelta(hours=2), 0, moving=True)["status"] == "ok"


async def test_another_tenants_integrations_never_show(client):
    world()
    other = make_tenant("Other SOC")
    org = make_organization(other, "Other Org")
    with owner_conn() as c:
        c.execute("INSERT INTO integrations (id, tenant_id, organization_id, plugin, name, config, enabled, version) "
                  "VALUES (gen_random_uuid(), %s, %s, 'servicenow', 'OTHER-SNOW', '{}'::jsonb, true, 1)", (other, org))
    await sign_in(client, "lead@acme.test")
    d = (await client.get("/api/v1/status")).json()
    assert d["integrations"] == []


async def test_an_analyst_sees_only_the_integrations_of_their_organizations(client):
    from tests.conftest import make_user
    w = world()
    other = make_organization(w["tid"], "Energia Nord")
    with owner_conn() as c:
        for org, name in ((w["bo"], "BO-SNOW"), (other, "ENN-SNOW")):
            c.execute("INSERT INTO integrations (id, tenant_id, organization_id, plugin, name, config, enabled, version) "
                      "VALUES (gen_random_uuid(), %s, %s, 'servicenow', %s, '{}'::jsonb, true, 1)", (w["tid"], org, name))
    ana = make_user("ana@acme.test", "analyst", w["tid"], mfa_required=False)
    with owner_conn() as c:
        c.execute("UPDATE users SET all_organizations = false WHERE id = %s", (ana,))
        c.execute("INSERT INTO user_organizations (user_id, organization_id, tenant_id) VALUES (%s,%s,%s)",
                  (ana, w["bo"], w["tid"]))
    await sign_in(client, "ana@acme.test")
    d = (await client.get("/api/v1/status")).json()
    assert [x["name"] for x in d["integrations"]] == ["BO-SNOW"]
