"""The reputation of an indicator of a case or of an alarm: what the investigations found, and a new reading on request."""

import json
import uuid

import pytest

from app.connectors.contract import Connector, Context, Manifest, Operation, Param, Record
from app.integrations import registry
from tests.conftest import owner_conn, sign_in
from tests.test_case_grouping import _alarm, _group, _row, _world
from tests.test_case_own_life import _add_run

BAD = "cdn-update-check.top"


class FakeIntel(Connector):
    manifest = Manifest(name="fakeintel", label="Fake Intel", version="1", type="threat_intel", vendor="Test",
                        description="t", external=True)
    config_schema = {"type": "object", "required": ["api_key"], "properties": {
        "api_key": {"type": "string", "secret": True, "title": "API key"}}}
    operations = (Operation("ip_report", "IP", "An address.", "indicator", {"ip": Param("IP", pattern=r"[0-9.]{7,15}")}),
                  Operation("domain_report", "Domain", "A domain.", "indicator",
                            {"domain": Param("Domain", pattern=r"[a-z0-9.-]+\.[a-z]{2,}")}))
    seen: list = []

    def origins(self, config):
        return ["https://intel.example.com"]

    def test_connection(self, ctx: Context) -> str:
        return "ok"

    def run(self, ctx: Context, operation, args):
        FakeIntel.seen.append((operation, args))
        return [Record(kind="indicator", id=next(iter(args.values())), title="Flagged as suspicious")]


@pytest.fixture
def intel():
    registry.set_connectors({"fakeintel": FakeIntel()})
    FakeIntel.seen = []
    yield
    registry.set_connectors(None)


async def _case(w) -> uuid.UUID:
    other = _alarm(w, "DNS beaconing", hours_ago=1, account="a.ferri")
    await _group()
    case_id = _row(other, "case_id")
    assert case_id
    with owner_conn() as c:
        for value, kind in ((BAD, "dnsresolution"), ("10.0.0.9", "ip")):
            c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) "
                      "SELECT tenant_id, id, %s, %s FROM alarms WHERE id = %s",
                      (kind, value, other))
    w["other"] = other
    return case_id


async def _configure(client, w) -> None:
    await sign_in(client, "root@nexum.test")
    p = (await client.get("/api/v1/platform/integrations")).json()
    await client.put("/api/v1/platform/integrations", json={"version": p["version"], "enabled": ["fakeintel"],
                                                             "allow_private": False})
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "admin@acme.test")
    r = await client.post(f"/api/v1/organizations/{w['bo']}/integrations", json={
        "plugin": "fakeintel", "name": "Intel", "config": {"api_key": "k"}})
    assert r.status_code == 201, r.text


async def test_what_the_investigations_found_is_read_without_asking_again(client, intel):
    w = _world()
    case_id = await _case(w)
    await _configure(client, w)
    url = f"/api/v1/cases/{case_id}/reputation"
    assert (await client.get(url, params={"value": BAD})).json() == {"answers": [], "can_ask": True}
    run = await _add_run(w, w["other"], result={"verdict": {"outcome": "true_positive_malicious", "confidence": 0.9}})
    with owner_conn() as c:
        for seq, title in ((1, "Not flagged"), (2, "Flagged as suspicious")):
            c.execute("INSERT INTO investigation_steps (id, tenant_id, run_id, alarm_id, seq, kind, status, data, version, "
                      "created_at) SELECT gen_random_uuid(), tenant_id, %s, id, %s, 'lookup', 'ok', %s, 1, "
                      "now() + %s * interval '1 second' FROM alarms WHERE id = %s",
                      (run, seq, json.dumps({"integration": "Intel", "product": "Fake Intel", "type": "threat_intel",
                                             "args": {"domain": BAD.upper()},
                                             "records": [{"kind": "indicator", "id": BAD, "title": title}]}), seq, w["other"]))
    [answer] = (await client.get(url, params={"value": BAD})).json()["answers"]
    assert answer["product"] == "Fake Intel" and answer["records"][0]["title"] == "Flagged as suspicious"  # the latest
    of_alarm = (await client.get(f"/api/v1/alarms/{w['other']}/reputation", params={"value": BAD})).json()
    assert of_alarm["answers"] == [answer] and of_alarm["can_ask"]
    assert FakeIntel.seen == []


async def test_asking_now_uses_the_operation_that_takes_the_value_and_sends_nothing_internal(client, intel):
    w = _world()
    case_id = await _case(w)
    await _configure(client, w)
    url = f"/api/v1/cases/{case_id}/reputation"
    [answer] = (await client.post(url, json={"value": BAD})).json()["answers"]
    assert answer["records"][0]["id"] == BAD and answer["error"] is None
    assert FakeIntel.seen == [("domain_report", {"domain": BAD})]
    [answer] = (await client.post(url, json={"value": "10.0.0.9"})).json()["answers"]
    assert answer["records"] == [] and "outside the organization" in answer["error"] and len(FakeIntel.seen) == 1


async def test_only_the_entities_of_a_case_one_can_read(client, intel):
    w = _world()
    case_id = await _case(w)
    await _configure(client, w)
    r = await client.post(f"/api/v1/cases/{case_id}/reputation", json={"value": "example.com"})
    assert r.status_code == 404 and FakeIntel.seen == []
    assert (await client.get(f"/api/v1/cases/{uuid.uuid4()}/reputation", params={"value": BAD})).status_code == 404
