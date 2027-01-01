"""*Add to a case*: the cases offered to an open alarm, and how it enters one, open or closed."""

from tests.conftest import make_alarm, make_organization, make_user, owner_conn, sign_in
from tests.test_ai import world
from tests.test_cases import _entity, _row, _set

C = "/api/v1/cases"
IP = "185.220.101.34"  # a public address: reserved ones tie nothing


async def _case(client, w, *names, ip=None):
    ids = [str(make_alarm(w["tid"], w["bo"], w["k"], n, "low")) for n in names]
    if ip:
        _entity(w["tid"], ids[0], "ip", ip)
    r = await client.post(C, json={"alarm_ids": ids})
    assert r.status_code == 201, r.text
    return r.json(), ids


async def _offered(client, alarm, q=""):
    r = await client.get(f"/api/v1/alarms/{alarm}/case-candidates", params={"q": q} if q else {})
    assert r.status_code == 200, r.text
    return [(x["ref"], [s["value"] for s in x["shared"]]) for x in r.json()["items"]]


async def _close(client, case):
    version = (await client.get(f"{C}/{case['id']}")).json()["version"]
    r = await client.post(f"{C}/{case['id']}/actions", json={"action": "close", "version": version, "outcome": "benign",
                                                                   "note": "x"})
    assert r.status_code == 200, r.text
    return r.json()["version"]


async def test_cases_with_something_in_common_come_first_closed_ones_too(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    alone = w["alarm"]
    _entity(w["tid"], alone, "ip", IP)
    tied, _ = await _case(client, w, "A1", "A2", ip=IP)
    other, _ = await _case(client, w, "B1", "B2")
    old, _ = await _case(client, w, "C1", "C2")
    await _close(client, tied)
    await _close(client, old)
    assert await _offered(client, alone) == [(tied["ref"], [IP]), (other["ref"], [])]  # a closed one only when it is tied
    assert await _offered(client, alone, old["ref"]) == [(old["ref"], [])]             # or looked for
    assert await _offered(client, alone, "nothing-like-this") == []


async def test_only_the_cases_of_the_organization_of_the_alarm(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    mine, _ = await _case(client, w, "A1", "A2")
    elsewhere = make_organization(w["tid"], "Elsewhere")
    stranger = make_alarm(w["tid"], elsewhere, w["k"], "Theirs", "low")
    assert [r for r, _ in await _offered(client, w["alarm"])] == [mine["ref"]]
    assert await _offered(client, stranger) == []
    make_user("view@acme.test", "viewer", w["tid"])
    await sign_in(client, "view@acme.test")
    assert (await client.get(f"/api/v1/alarms/{w['alarm']}/case-candidates")).status_code == 403


async def test_added_to_an_open_case(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    case, _ = await _case(client, w, "A1", "A2")
    version = (await client.get(f"{C}/{case['id']}")).json()["version"]
    body = {"alarm_id": str(w["alarm"]), "version": version}
    r = await client.post(f"{C}/{case['id']}/alarms", json=body)
    assert r.status_code == 200 and r.json()["alarm_count"] == 3, r.text
    assert str(_row(w["alarm"], "case_id")) == case["id"]
    assert (await client.post(f"{C}/{case['id']}/alarms", json=body)).json()["error"]["code"] == "alarm_in_case"


async def test_a_closed_case_is_opened_again_first_and_only_when_asked(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    case, ids = await _case(client, w, "A1", "A2")
    version = await _close(client, case)
    _set(ids[1], outcome="false_positive")  # decided apart: it stays closed
    body = {"alarm_id": str(w["alarm"]), "version": version}
    r = await client.post(f"{C}/{case['id']}/alarms", json=body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "case_is_closed", r.text
    assert _row(w["alarm"], "case_id") is None and _row(ids[0], "state") == "closed"
    stale = await client.post(f"{C}/{case['id']}/alarms", json={**body, "version": version - 1, "reopen": True, "note": "Why"})
    assert stale.status_code == 409 and _row(ids[0], "state") == "closed"
    r = await client.post(f"{C}/{case['id']}/alarms", json={**body, "reopen": True, "note": "Reopened to add one"})
    assert r.status_code == 200, r.text
    assert r.json()["state"] != "closed" and r.json()["outcome"] is None and r.json()["alarm_count"] == 3
    assert [_row(i, "state") == "closed" for i in ids] == [False, True]
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM journal_entries WHERE alarm_id = %s AND body = 'Reopened to add one'",
                         (ids[0],)).fetchone()[0] == 1
