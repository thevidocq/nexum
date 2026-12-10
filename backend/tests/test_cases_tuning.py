"""Cases (correlation at import, detach, merge, case context and verdict for the whole case) and detection tuning
(proposal after repeated false positives, decision, known false positives for the investigation)."""

import uuid

from app.cases import correlation
from app.core.db import session_scope
from app.models import Alarm, Connector
from app.tuning import service as tuning
from tests.conftest import make_alarm, owner_conn, sign_in
from tests.test_ai import world


def _entity(tid, alarm, typ, value):
    with owner_conn() as c:
        c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)", (tid, alarm, typ, value))


def _rule(alarm, rule):
    with owner_conn() as c:
        c.execute("UPDATE alarms SET rule_name = %s WHERE id = %s", (rule, alarm))


async def _correlate(w, ids):
    async with session_scope("tenant", w["tid"]) as db:
        conn = await db.get(Connector, w["k"])
        n = await correlation.correlate(db, conn, ids)
        await db.commit()
    return n


def _case_of(alarm):
    with owner_conn() as c:
        return c.execute("SELECT case_id FROM alarms WHERE id = %s", (alarm,)).fetchone()[0]


async def test_duplicate_and_chain_correlation_then_detach_and_merge(client):
    w = world()  # alarm with account a.ferri, host BO-WS-0114, private and public IPs
    _rule(w["alarm"], "Impossible travel")
    dup = make_alarm(w["tid"], w["bo"], w["k"], "Impossible travel again", minutes_ago=1)
    _rule(dup, "Impossible travel")
    _entity(w["tid"], dup, "account", "A.Ferri@bancaorizzonte.it")
    lone = make_alarm(w["tid"], w["bo"], w["k"], "Only a private IP")
    _entity(w["tid"], lone, "ip", "10.10.4.7")  # private: never joins
    assert await _correlate(w, [dup, lone]) == 1
    case_id = _case_of(dup)
    assert case_id and _case_of(w["alarm"]) == case_id and _case_of(lone) is None

    chain = make_alarm(w["tid"], w["bo"], w["k"], "Suspicious inbox rule")
    _rule(chain, "Inbox rule")
    _entity(w["tid"], chain, "host", "bo-ws-0114")
    assert await _correlate(w, [chain]) == 1 and _case_of(chain) == case_id

    await sign_in(client, "admin@acme.test")
    listed = (await client.get("/api/v1/cases")).json()
    assert listed[0]["alarm_count"] == 3 and listed[0]["reason"] == "chain" and listed[0]["ref"].startswith("C-")
    detail = (await client.get(f"/api/v1/cases/{case_id}")).json()
    assert [a["title"] for a in detail["alarms"]][-1] == "Suspicious inbox rule"
    alarm = (await client.get(f"/api/v1/alarms/{chain}")).json()
    assert alarm["case"]["ref"] == listed[0]["ref"]
    queue = (await client.get("/api/v1/alarms")).json()
    assert any(i["case"] and i["case"]["id"] == str(case_id) for i in queue["items"])

    out = (await client.post(f"/api/v1/cases/{case_id}/alarms/{chain}/detach", json={"version": detail["version"]})).json()
    assert out["alarm_count"] == 2 and out["reason"] == "manual" and _case_of(chain) is None
    stale = await client.post(f"/api/v1/cases/{case_id}/alarms/{dup}/detach", json={"version": detail["version"]})
    assert stale.status_code == 409

    # A second case, merged into the first.
    other = make_alarm(w["tid"], w["bo"], w["k"], "Inbox rule again")
    _rule(other, "Inbox rule")
    _entity(w["tid"], other, "host", "BO-WS-0114")
    _entity(w["tid"], chain, "url", "https://evil.example.com/x")
    _entity(w["tid"], other, "url", "https://evil.example.com/x")
    async with session_scope("tenant", w["tid"]) as db:  # 'other' would join the case; make it pair with 'chain'
        await db.execute(Alarm.__table__.update().where(Alarm.id == w["alarm"]).values(state="closed", outcome="benign"))
        await db.execute(Alarm.__table__.update().where(Alarm.id == dup).values(state="closed", outcome="benign"))
        await db.commit()
    assert await _correlate(w, [other]) == 1
    second = _case_of(other)
    assert second != case_id and _case_of(chain) == second
    a = (await client.get(f"/api/v1/cases/{case_id}")).json()
    b = (await client.get(f"/api/v1/cases/{second}")).json()
    merged = (await client.post(f"/api/v1/cases/{case_id}/merge", json={"version": a["version"], "other_id": str(second),
                                                                        "other_version": b["version"]})).json()
    assert merged["alarm_count"] == 4 and (await client.get(f"/api/v1/cases/{second}")).status_code == 404

    async with session_scope("tenant", w["tid"]) as db:
        from app.cases import service
        ctx = await service.context_for(db, await db.get(Alarm, other))
    assert ctx["case"] == merged["ref"] and len(ctx["other_alarms"]) == 3


async def test_correlation_can_be_turned_off(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "correlation": {"enabled": False, "window_hours": 24, "chains": True, "apply_verdict_to_case": True}}})
    assert r.status_code == 200, r.text
    dup = make_alarm(w["tid"], w["bo"], w["k"], "Sign-in of a.ferri from an unusual country")
    _entity(w["tid"], dup, "account", "a.ferri@bancaorizzonte.it")
    assert await _correlate(w, [dup]) == 0


async def test_tuning_proposal_after_false_positives(client):
    w = world()
    ids = []
    for i in range(5):
        a = make_alarm(w["tid"], w["bo"], w["k"], f"Backup job login {i}", external_id=f"fp-{i}")
        _rule(a, "Service account logon")
        _entity(w["tid"], a, "account", "svc-backup@bancaorizzonte.it")
        _entity(w["tid"], a, "host", f"BO-SRV-{i}")
        ids.append(a)
    with owner_conn() as c:
        c.execute("UPDATE alarms SET state = 'closed', outcome = 'false_positive', closed_at = now() WHERE id = ANY(%s)",
                  (ids[:4],))
    assert (await tuning.scan())["created"] == 0  # 4 < 5
    with owner_conn() as c:
        c.execute("UPDATE alarms SET state = 'closed', outcome = 'false_positive', closed_at = now() WHERE id = %s", (ids[4],))
    assert (await tuning.scan())["created"] == 1
    assert (await tuning.scan())["created"] == 0  # one open proposal per rule

    await sign_in(client, "admin@acme.test")
    [p] = (await client.get("/api/v1/tuning")).json()
    assert p["false_positives"] == 5 and p["drafted_by"] == "rules"
    assert p["common"] == [{"type": "account", "value": "svc-backup@bancaorizzonte.it", "share": 1.0}]
    assert 'not(UserPrincipalName in~ ("svc-backup@bancaorizzonte.it"))' in p["exclusion"]
    r = await client.post(f"/api/v1/tuning/{p['id']}/decision", json={"decision": "accepted", "version": p["version"],
                                                                       "note": "Applied in Sentinel"})
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    again = await client.post(f"/api/v1/tuning/{p['id']}/decision", json={"decision": "dismissed", "version": p["version"]})
    assert again.status_code == 409

    fresh = make_alarm(w["tid"], w["bo"], w["k"], "Backup job login 9")
    _rule(fresh, "Service account logon")
    async with session_scope("tenant", w["tid"]) as db:
        known = await tuning.known_false_positives(db, await db.get(Alarm, fresh))
    assert len(known) == 5 and "account: svc-backup@bancaorizzonte.it" in known[0]["entities"]
    assert uuid.UUID(p["id"])
