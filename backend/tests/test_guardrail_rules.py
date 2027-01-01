"""The rules an organization adds to its guardrails: matching, what each action does, and managing them."""

import json
import uuid

import pytest

from app.ai import runs
from app.cases import analyses, case_runs, chains
from app.core.db import session_scope
from app.guardrails.matching import Facts, Matcher, clean
from app.models import Alarm, Case
from tests.conftest import make_alarm, make_connector, make_organization, make_tenant, make_user, owner_conn, sign_in
from tests.sentinel_fake import FakeAzure, incident
from tests.test_ai import world
from tests.test_ingestion import run as ingest
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_source_updates import _investigate, _setup, _verdict_model

ANALYST, NO_AUTO, NO_DUP = {"type": "analyst"}, {"type": "no_automatic"}, {"type": "no_duplicate"}


def _when(field: str, op: str, *values: str) -> dict:
    return {"field": field, "op": op, "values": list(values)}


def _rule(name: str, conditions: list, *actions: dict) -> dict:
    return {"name": name, "conditions": conditions, "actions": list(actions)}


async def _create(client, org, body: dict) -> dict:
    r = await client.post(f"/api/v1/organizations/{org}/guardrail-rules", json=body)
    assert r.status_code == 201, r.text
    return next(x for x in r.json()["rules"] if x["name"] == body["name"])


def _sql(q: str, *args):
    with owner_conn() as c:
        return c.execute(q, args).fetchall()


def _sql_do(q: str) -> None:
    with owner_conn() as c:
        c.execute(q)


@pytest.mark.parametrize(("condition", "expected"), [
    (_when("host", "one_of", "OSL-DC01"), True),                      # short name, the entity in full
    (_when("host", "one_of", "osl-dc01.other.local"), False),         # two full names, two hosts
    (_when("host", "starts_with", "osl-dc"), True),
    (_when("host", "contains", "dc02"), False),
    (_when("account", "starts_with", "adm-"), True),                  # CORP\adm-rossi
    (_when("account", "starts_with", "corp\\adm-"), True),
    (_when("account", "one_of", "adm-rossi"), True),
    (_when("ip", "one_of", "10.20.0.0/24"), True),
    (_when("ip", "one_of", "10.20.1.15"), False),
    (_when("ip", "one_of", "192.0.2.0/24"), True),                    # written as IPv6
    (_when("ip", "one_of", "::ffff:192.0.2.0/120"), True),
    (_when("host", "one_of", "dc"), True),                            # short names of any length
    (_when("detection", "contains", "replication"), True),
    (_when("severity", "one_of", "low", "medium"), True),
    (_when("outcome", "one_of", "benign"), False),                    # no verdict yet
])
def test_a_condition_reads_names_as_nexum_does(condition, expected):
    facts = Facts("medium", "Suspicious replication request", [
        ("host", "OSL-DC01.corp.local"), ("account", "CORP\\adm-rossi"), ("ip", "10.20.0.15"), ("ip", "not-an-ip"),
        ("ip", "::ffff:192.0.2.9"), ("host", "dc.corp.local")])
    assert Matcher(clean([condition]))(facts) is expected
    assert Matcher(clean([condition, _when("severity", "one_of", "critical")]))(facts) is False  # all must hold


async def test_rules_are_managed_with_their_checks(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    url = f"/api/v1/organizations/{w['bo']}/guardrail-rules"
    host = _when("host", "one_of", " BO-DC01 ", "BO-DC01", "")
    rule = await _create(client, w["bo"], _rule("  Domain   controllers ", [host], ANALYST) | {"name": "Domain controllers"})
    assert rule["conditions"][0]["values"] == ["BO-DC01"] and rule["enabled"] and rule["hits"] == 0
    for body, code in (
            (_rule("domain CONTROLLERS", [host], ANALYST), "guardrail_rule_name_taken"),
            (_rule(" ", [host], ANALYST), "guardrail_rule_name"),
            (_rule("x", [], ANALYST), "guardrail_rule_condition"),
            (_rule("x", [_when("ip", "one_of", "10.0.0.999")], ANALYST), "guardrail_rule_ip"),
            (_rule("x", [_when("ip", "contains", "10")], ANALYST), "guardrail_rule_condition"),
            (_rule("x", [host]), "guardrail_rule_action"),
            (_rule("x", [host], ANALYST, ANALYST), "guardrail_rule_action"),
            (_rule("x", [host], {"type": "min_severity"}), "guardrail_rule_action"),
            (_rule("x", [_when("outcome", "one_of", "benign")], NO_AUTO), "guardrail_rule_outcome")):
        r = await client.post(url, json=body)
        assert r.status_code in (409, 422) and r.json()["error"]["code"] == code, (code, r.text)
    body = {**_rule("DC", [host], ANALYST, NO_DUP), "enabled": False, "version": 1}
    r = await client.patch(f"{url}/{rule['id']}", json=body)
    assert r.status_code == 200, r.text
    [changed] = r.json()["rules"]
    assert (changed["name"], changed["enabled"], changed["version"], len(changed["actions"])) == ("DC", False, 2, 2)
    assert (await client.patch(f"{url}/{rule['id']}", json=body)).status_code == 409
    detail = (await client.get(f"{url}/{rule['id']}")).json()
    assert [c["action"] for c in detail["changes"]] == ["updated", "created"] and r.json()["last_change"]
    assert (await client.delete(f"{url}/{rule['id']}", params={"version": 1})).status_code == 409
    assert (await client.delete(f"{url}/{rule['id']}", params={"version": 2})).json()["rules"] == []


async def test_another_tenants_rules_are_not_reachable(client):
    w = world()
    other = make_organization(make_tenant("Other MSSP"), "Elsewhere")
    sibling = make_organization(w["tid"], "Sibling")
    await sign_in(client, "admin@acme.test")
    rule = await _create(client, w["bo"], _rule("DC", [_when("host", "one_of", "x")], ANALYST))
    body = _rule("DC", [_when("host", "one_of", "x")], ANALYST)
    assert (await client.post(f"/api/v1/organizations/{other}/guardrail-rules", json=body)).status_code == 404
    preview = f"/api/v1/organizations/{other}/guardrail-rules/preview"
    assert (await client.post(preview, json={"conditions": body["conditions"]})).status_code == 404
    assert (await client.get(f"/api/v1/organizations/{sibling}/guardrail-rules/{rule['id']}")).status_code == 404


async def test_preview_says_which_alarms_it_would_have_touched(client):
    w = world()
    make_alarm(w["tid"], w["bo"], w["k"], "Port scan")
    await sign_in(client, "admin@acme.test")
    r = await client.post(f"/api/v1/organizations/{w['bo']}/guardrail-rules/preview",
                          json={"conditions": [_when("host", "starts_with", "bo-ws")]})
    assert r.status_code == 200, r.text
    assert r.json()["count"] == 1 and r.json()["alarms"][0]["alarm_id"] == str(w["alarm"])


async def test_severity_is_raised_at_the_import_and_stays_raised(client):
    tid = make_tenant("Ingest SOC")
    org = make_organization(tid, "Banca Orizzonte")
    cid = make_connector(tid, org, min_severity="high")  # medium alarms are not imported, unless a rule raises them
    make_user("admin@acme.test", "tenant_admin", tid)
    await sign_in(client, "admin@acme.test")
    rule = await _create(client, org, _rule("Travel", [_when("detection", "contains", "travel")],
                                            {"type": "min_severity", "value": "critical"}))
    fake = FakeAzure([incident("a1", 1, modified_ago=30, severity="Medium", title="Impossible travel")])
    assert (await ingest(cid, fake)).result.created == 1
    fake.incidents = [incident("a1", 1, modified_ago=1, severity="Medium", title="Impossible travel", status="Active")]
    assert (await ingest(cid, fake)).result.updated == 1
    assert _sql("SELECT severity, source_severity FROM alarms") == [("critical", "Medium")]
    assert _sql("SELECT count(*) FROM guardrail_events WHERE rule_id = %s", uuid.UUID(rule["id"]))[0][0] == 1  # once
    assert _sql("SELECT details->>'from', details->>'to' FROM journal_entries WHERE details->>'event' = 'rule_severity'") \
        == [("medium", "critical")]


async def test_an_alarm_kept_out_of_series(client):
    tid = make_tenant("Ingest SOC")
    org = make_organization(tid, "Banca Orizzonte")
    cid = make_connector(tid, org)
    make_user("admin@acme.test", "tenant_admin", tid)
    await sign_in(client, "admin@acme.test")
    await _create(client, org, _rule("Alone", [_when("severity", "one_of", "high")], NO_DUP))
    await ingest(cid, FakeAzure([incident("a1", 1, modified_ago=30), incident("a2", 2, modified_ago=20)]))
    assert _sql("SELECT count(*) FROM alarms WHERE duplicate_of IS NOT NULL")[0][0] == 0
    assert _sql("SELECT count(*) FROM guardrail_events WHERE detail = 'no_duplicate'")[0][0] == 1  # the one that repeated
    # In a case, neither is assessed with the analysis of the other.
    case = _case({"tid": tid, "bo": org, "alarm": _sql("SELECT id FROM alarms WHERE external_id = 'a1'")[0][0]},
                 _sql("SELECT id FROM alarms WHERE external_id = 'a2'")[0][0])
    async with session_scope("tenant", tid) as db:
        assert [len(g.alarms) for g in await analyses.groups(db, await db.get(Case, case))] == [1, 1]
    _sql_do("UPDATE guardrail_rules SET enabled = false")
    async with session_scope("tenant", tid) as db:
        assert [len(g.alarms) for g in await analyses.groups(db, await db.get(Case, case))] == [2]


async def test_an_occurrence_the_source_adds_a_host_to(client):
    """Through the import: two identical incidents are a series; one then gets a host nobody has looked at."""
    tid = make_tenant("Ingest SOC")
    org = make_organization(tid, "Banca Orizzonte")
    cid = make_connector(tid, org)
    fake = FakeAzure([incident("a1", 1, modified_ago=30)])
    await ingest(cid, fake)
    fake.incidents = [incident("a2", 2, modified_ago=20)]  # after the first: in one page the order is by id
    await ingest(cid, fake)
    assert _sql("SELECT state FROM alarms WHERE external_id = 'a2'") == [("in_series",)]
    fake.incidents = [incident("a2", 2, modified_ago=2, status="Active")]
    await ingest(cid, fake)
    assert _sql("SELECT state FROM alarms WHERE external_id = 'a2'") == [("in_series",)]  # changed, with the same entities
    fake.entities = [*fake.entities, {"kind": "Host", "properties": {"hostName": "dc02", "dnsDomain": "corp.local"}}]
    fake.incidents = [incident("a2", 2, modified_ago=1, status="Active")]
    await ingest(cid, fake)
    assert _sql("SELECT state, duplicate_of FROM alarms WHERE external_id = 'a2'") == [("new", None)]
    assert _sql("SELECT count(*) FROM audit_log WHERE action = 'alarm.duplicate.separated'")[0][0] == 1


def _case(w, other) -> uuid.UUID:
    """A case of the world's alarm, its lead, and another."""
    case = uuid.uuid4()
    with owner_conn() as c:
        c.execute("INSERT INTO cases (id, tenant_id, organization_id, number, title, reason, main_alarm_id, severity, version, "
                  "alarm_count, status) VALUES (%s,%s,%s,1,'c','grouping',%s,'high',1,2,'to_verify')",
                  (case, w["tid"], w["bo"], w["alarm"]))
        c.execute("UPDATE alarms SET case_id = %s, case_status = 'to_verify' WHERE id IN (%s, %s)", (case, w["alarm"], other))
    return case


async def _automatic(client, w) -> int:
    with owner_conn() as c:
        c.execute("UPDATE alarms SET grouping_checked_at = now()")
    async with session_scope("platform") as db:
        await runs.queue_automatic(db)
    return _sql("SELECT count(*) FROM ai_runs WHERE organization_id = %s", w["bo"])[0][0]


async def _turn_on(client) -> None:
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "low"}}})
    assert r.status_code == 200, r.text


async def test_no_automatic_investigation_counted_once(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    await _turn_on(client)
    rule = await _create(client, w["bo"], _rule("Scanner", [_when("ip", "one_of", "10.10.4.7")], NO_AUTO))
    assert await _automatic(client, w) == 0 and await _automatic(client, w) == 0
    assert _sql("SELECT count(*) FROM guardrail_events")[0][0] == 1
    # Turned off, the alarm is investigated again.
    await client.patch(f"/api/v1/organizations/{w['bo']}/guardrail-rules/{rule['id']}", json={
        "name": "Scanner", "conditions": rule["conditions"], "actions": rule["actions"], "enabled": False, "version": 1})
    assert await _automatic(client, w) == 1


async def test_a_held_alarm_never_hides_its_case(client):
    w = world()
    other = make_alarm(w["tid"], w["bo"], w["k"], "Credential dumping")
    _case(w, other)
    await sign_in(client, "admin@acme.test")
    await _turn_on(client)
    await _create(client, w["bo"], _rule("Scanner", [_when("ip", "one_of", "10.10.4.7")], NO_AUTO))
    assert await _automatic(client, w) == 1


async def test_a_verdict_a_rule_leaves_to_the_analyst(client, simulated):  # noqa: F811
    w = await _setup(client, {"source_updates": "automatic", "auto_min_confidence": 80})
    rule = await _create(client, w["bo"], _rule("Workstation", [
        _when("host", "one_of", "BO-WS-0114"), _when("outcome", "one_of", "benign")], ANALYST))
    inv = await _investigate(client, w, _verdict_model("benign", 0.95))
    assert inv["review_state"] == "needs_analyst" and inv["result"]["verdict"]["rules"] == ["Workstation"]
    detail = (await client.get(f"/api/v1/organizations/{w['bo']}/guardrail-rules/{rule['id']}")).json()
    assert [(r["alarm_id"], r["detail"]) for r in detail["recent"]] == [(str(w["alarm"]), "analyst")]


async def test_a_rule_on_a_repeated_alarm_holds_the_approval(client, simulated):  # noqa: F811
    w = await _setup(client, {"source_updates": "automatic", "auto_min_confidence": 80})
    dup = make_alarm(w["tid"], w["bo"], w["k"], "Replication on the domain controller")
    with owner_conn() as c:
        c.execute("UPDATE alarms SET duplicate_of = %s, state = 'in_series' WHERE id = %s", (w["alarm"], dup))
    await _create(client, w["bo"], _rule("Replication", [_when("detection", "contains", "replication")], ANALYST))
    inv = await _investigate(client, w, _verdict_model("benign", 0.95))
    assert inv["review_state"] == "needs_analyst"
    assert _sql("SELECT alarm_id FROM guardrail_events WHERE detail = 'analyst'") == [(dup,)]


async def test_a_rule_does_not_stop_applying_because_it_raised_the_severity(client):
    tid = make_tenant("Ingest SOC")
    org = make_organization(tid, "Banca Orizzonte")
    cid = make_connector(tid, org)
    make_user("admin@acme.test", "tenant_admin", tid)
    await sign_in(client, "admin@acme.test")
    medium = [_when("severity", "one_of", "medium")]
    await _create(client, org, _rule("Medium", medium, {"type": "min_severity", "value": "critical"}, NO_DUP))
    await ingest(cid, FakeAzure([incident("a1", 1, modified_ago=30, severity="Medium"),
                                 incident("a2", 2, modified_ago=20, severity="Medium")]))
    assert _sql("SELECT severity, base_severity, duplicate_of FROM alarms") == [("critical", "medium", None)] * 2
    r = await client.post(f"/api/v1/organizations/{org}/guardrail-rules/preview", json={"conditions": medium})
    assert r.json()["count"] == 2


async def test_a_changed_rule_releases_what_it_no_longer_matches(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    await _turn_on(client)
    rule = await _create(client, w["bo"], _rule("Scanner", [_when("ip", "one_of", "10.10.4.0/24")], NO_AUTO))
    assert await _automatic(client, w) == 0
    r = await client.patch(f"/api/v1/organizations/{w['bo']}/guardrail-rules/{rule['id']}", json={
        "name": "Scanner", "conditions": [_when("ip", "one_of", "10.99.0.1")], "actions": rule["actions"], "enabled": True,
        "version": 1})
    assert r.status_code == 200 and await _automatic(client, w) == 1


async def test_alarms_left_out_never_keep_the_others_waiting(client, monkeypatch):
    w = world()
    other = make_organization(w["tid"], "Off")
    for n in range(5):
        make_alarm(w["tid"], other, w["k"], f"Older {n}", minutes_ago=10)
    await sign_in(client, "admin@acme.test")
    view = (await client.get(f"/api/v1/organizations/{w['bo']}/ai")).json()
    r = await client.patch(f"/api/v1/organizations/{w['bo']}/ai", json={"version": view["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "low"}}})
    assert r.status_code == 200, r.text
    monkeypatch.setattr(runs, "AUTO_PAGE", 2)
    assert await _automatic(client, w) == 1


async def test_input_the_database_cannot_hold_is_refused(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    url = f"/api/v1/organizations/{w['bo']}/guardrail-rules"
    for name, value in (("a\x00b", "x"), ("a", "\x00")):
        r = await client.post(url, json=_rule(name, [_when("host", "one_of", value)], ANALYST))
        assert r.status_code == 422, r.text
    r = await client.post(url, content=b'{"name":"a","conditions":[{"field":"host","op":"one_of","values":["\\ud800"]}],'
                                       b'"actions":[{"type":"analyst"}]}', headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    assert (await client.delete(f"{url}/{uuid.uuid4()}", params={"version": 10**30})).status_code == 422


@pytest.mark.parametrize("state", ["approved", "rejected"])
async def test_a_decided_verdict_is_not_asked_again_about_the_same_alarms(client, state):
    """The alarms the verdict left out stay in the case (guardrail off): the approval starts no new investigation, nor does
    a rejection without one."""
    w = world()
    other = make_alarm(w["tid"], w["bo"], w["k"], "Credential dumping")
    case = _case(w, other)
    await sign_in(client, "admin@acme.test")
    await _turn_on(client)
    run = uuid.uuid4()
    with owner_conn() as c:
        c.execute("INSERT INTO ai_runs (id, tenant_id, organization_id, alarm_id, mode, trigger, status, kind, investigation_id, "
                  "requested_label, review_state, result, version, input_tokens, output_tokens, case_id) VALUES (%s,%s,%s,%s,"
                  "'llm','automatic',"
                  "'succeeded','investigation',%s,'automatic',%s,%s,1,0,0,%s)",
                  (run, w["tid"], w["bo"], w["alarm"], run, state,
                   json.dumps({"verdict": {"chain": {"alarms": [], "assessed": [], "offered": [str(other)]}}}), case))
    async with session_scope("tenant", w["tid"]) as db:
        assert await case_runs.after_decision(db, case) is None


async def _approved(w, case, offered: list) -> None:
    run = uuid.uuid4()
    with owner_conn() as c:
        first = c.execute("SELECT investigation_id FROM ai_runs WHERE alarm_id = %s LIMIT 1", (w["alarm"],)).fetchone()
        c.execute("DELETE FROM ai_runs WHERE status = 'queued'")
        c.execute("INSERT INTO ai_runs (id, tenant_id, organization_id, alarm_id, mode, trigger, status, kind, investigation_id, "
                  "requested_label, review_state, result, version, input_tokens, output_tokens, created_at, case_id) "
                  "VALUES (%s,%s,%s,%s,'llm',"
                  "'automatic','succeeded','investigation',%s,'automatic','approved',%s,1,0,0,clock_timestamp(),%s)",
                  (run, w["tid"], w["bo"], w["alarm"], first[0] if first else run,
                   json.dumps({"verdict": {"chain": {"alarms": [], "assessed": [], "offered": offered}}}), case))


async def test_a_case_above_the_limit_is_assessed_a_part_at_a_time_and_ends(client):
    w = world()
    others = [make_alarm(w["tid"], w["bo"], w["k"], f"Step {n}") for n in range(3)]
    case = _case(w, others[0])
    with owner_conn() as c:
        c.execute("UPDATE alarms SET case_id = %s, case_status = 'to_verify' WHERE id = ANY(%s)", (case, others))
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "low"},
        "correlation": {**t["effective"]["correlation"], "max_candidates": 1}}})
    assert r.status_code == 200, r.text
    given = []
    for _ in range(5):
        async with session_scope("tenant", w["tid"]) as db:
            offered = [c["alarm_id"] for c in await chains.candidates(db, await db.get(Alarm, w["alarm"]))]
        given += offered
        await _approved(w, case, offered)
        async with session_scope("tenant", w["tid"]) as db:
            again = await case_runs.after_decision(db, case)
            await db.commit()
        if again is None:
            break
    assert again is None and sorted(given) == sorted(str(x) for x in others)  # each once
