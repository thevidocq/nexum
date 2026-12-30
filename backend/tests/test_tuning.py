"""Detection tuning: proposal after repeated false positives, decision, known false positives for the
investigation."""

import json
import uuid

from app.core.db import session_scope
from app.models import Alarm
from app.tuning import service as tuning
from tests.conftest import make_alarm, owner_conn, sign_in
from tests.test_ai import world


def _entity(tid, alarm, typ, value):
    with owner_conn() as c:
        c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)", (tid, alarm, typ, value))


def _rule(alarm, rule):
    with owner_conn() as c:
        c.execute("UPDATE alarms SET rule_name = %s WHERE id = %s", (rule, alarm))


async def test_tuning_proposal_after_false_positives(client):
    w = world()
    with owner_conn() as c:
        c.execute("INSERT INTO ai_settings (id, level, tenant_id, data, version) VALUES (%s, 'tenant', %s, %s, 1)",
                  (uuid.uuid4(), w["tid"], json.dumps({"tuning": {"enabled": True}})))  # off by default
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
        known = await tuning.known_false_positives(db, await db.get(Alarm, fresh), 90)
    assert len(known) == 5 and "account: svc-backup@bancaorizzonte.it" in known[0]["entities"]
    assert uuid.UUID(p["id"])
