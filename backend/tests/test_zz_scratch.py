import datetime as dt, json, uuid
from app.ai import runs, engine
from app.cases import case_runs
from app.core.db import session_scope
from app.models import AiRun, Case, Alarm
from tests.conftest import *  # noqa
from tests.conftest import make_alarm, make_connector, make_organization, make_tenant, make_user, owner_conn, sign_in
from tests.sentinel_fake import FakeAzure, incident
from tests.test_ai import world
from tests.test_ingestion import run as ingest
from tests.test_investigation import simulated  # noqa
from tests.test_source_updates import _investigate, _setup, _verdict_model, Source
from tests.test_guardrail_rules import _create, _rule, _when, _sql, _automatic, _turn_on, ANALYST, NO_AUTO, NO_DUP
from tests.test_guardrails import _get, _set, _item

async def _ingest_world(client, **kw):
    tid = make_tenant("Ingest SOC"); org = make_organization(tid, "BO"); cid = make_connector(tid, org, **kw)
    make_user("admin@acme.test", "tenant_admin", tid)
    await sign_in(client, "admin@acme.test")
    return tid, org, cid

async def test_a_severity_condition(client):
    tid, org, cid = await _ingest_world(client)
    await _create(client, org, _rule("M", [_when("severity", "one_of", "medium")], {"type": "min_severity", "value": "critical"}, ANALYST, NO_DUP, NO_AUTO))
    await ingest(cid, FakeAzure([incident("a1", 1, modified_ago=30, severity="Medium"), incident("a2", 2, modified_ago=20, severity="Medium")]))
    alarms = _sql("SELECT severity, duplicate_of IS NOT NULL FROM alarms ORDER BY external_id")
    from app.guardrails import rules
    async with session_scope("tenant", tid) as db:
        a = (await db.scalars(__import__("sqlalchemy").select(Alarm).limit(1))).first()
        fa = await rules.for_analyst(db, a, "benign")
        h = await rules.hold_automatic(db, await rules.active(db, org, "no_automatic"), a.id, None)
    raise AssertionError(f"RESULT alarms={alarms} for_analyst={len(fa)} held={h}")

async def test_b_edited_rule_keeps_holding(client):
    w = world(); await sign_in(client, "admin@acme.test"); await _turn_on(client)
    rule = await _create(client, w["bo"], _rule("S", [_when("ip", "one_of", "10.10.4.0/24")], NO_AUTO))
    a = await _automatic(client, w)
    r = await client.patch(f"/api/v1/organizations/{w['bo']}/guardrail-rules/{rule['id']}", json={
        "name": "S", "conditions": [_when("ip", "one_of", "10.99.0.1")], "actions": rule["actions"], "enabled": True, "version": 1})
    raise AssertionError(f"RESULT status={r.status_code} before={a} after_edit_runs={await _automatic(client, w)}")

async def test_c_platform_audit(client):
    world(); await sign_in(client, "root@nexum.test")
    url = "/api/v1/platform/guardrails"
    v = await _set(client, url, "min_confidence", value=70)
    d = await _get(client, f"{url}/min_confidence")
    v2 = await _set(client, url, "analyses_per_hour", value=500)
    raise AssertionError(f"RESULT now={_item(v,'min_confidence')['value']} audit={d['changes'][0]['before']}->{d['changes'][0]['after']} analyses set 500 reads {_item(v2,'analyses_per_hour')['value']}")

async def _loop(client, leftout_active):
    w = await _setup(client, {"source_updates": "automatic", "auto_min_confidence": 80})
    await _turn_on(client)
    await _set(client, f"/api/v1/organizations/{w['bo']}/guardrails", "case_left_out", active=leftout_active)
    other = make_alarm(w["tid"], w["bo"], w["k"], "Unrelated")
    with owner_conn() as c:
        c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,'host','BO-WS-0114')", (w["tid"], other))
        third = make_alarm(w["tid"], w["bo"], w["k"], "Third")
        case = uuid.uuid4()
        c.execute("INSERT INTO cases (id, tenant_id, organization_id, number, title, reason, lead_alarm_id, severity, version, "
                  "alarm_count, status) VALUES (%s,%s,%s,1,'c','grouping',%s,'high',1,2,'to_verify')", (case, w["tid"], w["bo"], w["alarm"]))
        c.execute("UPDATE alarms SET case_id = %s, case_status = 'to_verify', grouping_checked_at=now() WHERE id IN (%s, %s)", (case, w["alarm"], other))
    q = "New alarms grouped into the case, to assess: "
    ref = _sql("SELECT external_ref FROM alarms WHERE id=%s", other)[0][0]
    question = q + ref + ". Say for each whether it belongs to the same threat (in `chain`) and update the verdict."
    base = _verdict_model("benign", 0.95); follow = _verdict_model("benign", 0.95, question)
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    n = 0; states = []
    while run_id and n < 5:
        n += 1
        st = await engine.run_analysis(uuid.UUID(str(run_id)), transport=Source(base if n == 1 else follow))
        states.append((st, _sql("SELECT review_state, error_code, result->'verdict'->'chain'->'assessed', result->'verdict'->'check'->'issues' FROM ai_runs WHERE id=%s", run_id)[0]))
        nxt = _sql("SELECT id FROM ai_runs WHERE status='queued'")
        run_id = nxt[0][0] if nxt else None
    return n, run_id is not None, states

async def test_d_loop_off(client, simulated):
    raise AssertionError(f"RESULT {await _loop(client, False)}")

async def test_e_loop_on(client, simulated):
    raise AssertionError(f"RESULT {await _loop(client, True)}")

async def test_f_starvation(client):
    w = world(); await sign_in(client, "admin@acme.test"); await _turn_on(client)
    await _create(client, w["bo"], _rule("S", [_when("ip", "one_of", "10.10.4.7")], NO_AUTO))
    org2 = make_organization(w["tid"], "Two"); k2 = make_connector(w["tid"], org2, "TWO")
    with owner_conn() as c:
        for i in range(201):
            a = make_alarm(w["tid"], w["bo"], w["k"], f"scan {i}", minutes_ago=30)
            c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,'ip','10.10.4.7')", (w["tid"], a))
            case = uuid.uuid4()
            c.execute("INSERT INTO cases (id, tenant_id, organization_id, number, title, reason, lead_alarm_id, severity, version, "
                      "alarm_count, status) VALUES (%s,%s,%s,%s,'c','grouping',%s,'high',1,2,'to_verify')", (case, w["tid"], w["bo"], i+1, a))
            c.execute("UPDATE alarms SET case_id=%s, case_status='to_verify' WHERE id=%s", (case, a))
    make_alarm(w["tid"], org2, k2, "Real attack", "critical", minutes_ago=1)
    for _ in range(3): await _automatic(client, w)
    raise AssertionError(f"RESULT runs for other org: {_sql('SELECT count(*) FROM ai_runs WHERE organization_id=%s', org2)}")
