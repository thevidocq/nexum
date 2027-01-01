"""What ties an alarm to the others of its organization: the counts of its entities and the alarms behind each one."""

import uuid

from tests.conftest import owner_conn, sign_in
from tests.test_alarms import browser, make_alarm, world


def _entities(w, rows) -> None:
    with owner_conn() as c:
        for aid, typ, val in rows:
            c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)",
                      (w["tid"], aid, typ, val))


async def test_each_entity_says_how_many_alarms_it_is_in_and_which(client):
    w = world()
    low = make_alarm(w["tid"], w["bo"], w["k_bo"], "MFA denied", "low", minutes_ago=20)
    again = make_alarm(w["tid"], w["bo"], w["k_bo"], "MFA denied", "low", minutes_ago=10)
    old = make_alarm(w["tid"], w["bo"], w["k_bo"], "Old sign-in", "critical", minutes_ago=60 * 24 * 40)
    ana, ip = "l.bianchi@acme.test", "185.212.47.19"
    _entities(w, [(w["a1"], "account", ana), (w["a1"], "ip", ip), (w["a1"], "host", "WS-1"),
                  (w["a2"], "ip", ip), (w["a2"], "account", ana), (low, "account", "L.Bianchi@acme.test"),
                  (again, "account", ana), (w["a3"], "ip", ip), (old, "account", ana)])
    with owner_conn() as c:
        c.execute("UPDATE alarms SET duplicate_of = %s WHERE id = %s", (low, again))  # an occurrence repeats the first one
    await sign_in(client, "lead@acme.test")
    url = f"/api/v1/alarms/{w['a1']}/relations"
    r = (await client.get(url)).json()
    assert r["days"] == 30
    # Neither the other organization's, nor the old one, nor the occurrence.
    assert [(e["type"], e["value"], e["alarms"]) for e in r["entities"]] == [
        ("account", ana, 2), ("host", "WS-1", 0), ("ip", ip, 1)]
    of_ana = (await client.get(f"{url}/alarms", params={"value": ana})).json()
    # The most severe first.
    assert of_ana["total"] == 2 and [i["title"] for i in of_ana["items"]] == ["Encoded PowerShell", "MFA denied"]
    assert of_ana["items"][0]["shared"] == [{"type": "account", "value": ana}, {"type": "ip", "value": ip}]
    assert (await client.get(f"{url}/alarms", params={"value": "WS-1"})).json() == {"total": 0, "items": []}
    assert (await client.get(f"{url}/alarms", params={"value": "elsewhere"})).status_code == 404
    assert (await client.get(f"/api/v1/alarms/{uuid.uuid4()}/relations")).status_code == 404
    async with browser() as other:
        await sign_in(other, "ana@acme.test")
        assert (await other.get(f"/api/v1/alarms/{w['a3']}/relations")).status_code == 404  # out of scope


async def test_an_alarm_without_entities_has_no_relations(client):
    w = world()
    await sign_in(client, "lead@acme.test")
    assert (await client.get(f"/api/v1/alarms/{w['a1']}/relations")).json() == {"days": 30, "entities": []}
