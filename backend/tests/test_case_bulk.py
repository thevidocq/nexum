"""The actions on a selection of cases: on all the open alarms of each, a case whole or skipped."""

import uuid

from tests.conftest import make_alarm, make_connector, make_organization, make_tenant, make_user, owner_conn, sign_in


def _case(tid, org, k, name: str) -> dict:
    """A case with its lead, an alarm to verify, and one that repeats the lead."""
    lead, second, repeat = (make_alarm(tid, org, k, f"{name} {n}") for n in ("lead", "second", "repeat"))
    with owner_conn() as c:
        cid = c.execute("INSERT INTO cases (id, tenant_id, organization_id, title, subjects, reason, severity, status, "
                        "lead_alarm_id, alarm_count, version) VALUES (gen_random_uuid(), %s, %s, %s, '[\"h\"]', 'grouping', "
                        "'high', 'to_verify', %s, 2, 1) RETURNING id", (tid, org, name, lead)).fetchone()[0]
        c.execute("UPDATE alarms SET case_id = %s, case_status = 'to_verify' WHERE id = ANY(%s)", (cid, [lead, second]))
        c.execute("UPDATE alarms SET case_id = %s, duplicate_of = %s, state = 'in_series' WHERE id = %s", (cid, lead, repeat))
    return {"id": str(cid), "lead": lead, "second": second, "repeat": repeat}


def _analyst(email: str, tid, org) -> uuid.UUID:
    uid = make_user(email, "analyst", tid)
    with owner_conn() as c:
        c.execute("INSERT INTO user_organizations (user_id, organization_id, tenant_id) VALUES (%s, %s, %s)", (uid, org, tid))
    return uid


def _world() -> dict:
    tid = make_tenant("Acme")
    bo, en = make_organization(tid, "Banca Orizzonte"), make_organization(tid, "Energia Nord")
    kb, ke = make_connector(tid, bo, "BO"), make_connector(tid, en, "EN")
    make_user("lead@acme.test", "soc_lead", tid)
    make_user("view@acme.test", "viewer", tid)
    return {"ana": _analyst("ana@acme.test", tid, bo),
            "ben": _analyst("ben@acme.test", tid, bo),
            "one": _case(tid, bo, kb, "one"), "two": _case(tid, bo, kb, "two"), "other": _case(tid, en, ke, "other")}


def _alarms(case: dict) -> dict:
    with owner_conn() as c:
        found = c.execute("SELECT id, state, owner_id, outcome FROM alarms WHERE case_id = %s", (case["id"],)).fetchall()
    rows = {r[0]: r[1:] for r in found}
    return {n: rows[case[n]] for n in ("lead", "second", "repeat")}


async def _bulk(client, *cases: dict, **body):
    return await client.post("/api/v1/cases/bulk", json={"case_ids": [c["id"] for c in cases], **body})


async def test_cases_are_assigned_and_closed_with_all_their_open_alarms(client):
    w = _world()
    await sign_in(client, "lead@acme.test")
    out = (await _bulk(client, w["one"], w["other"], action="assign", user_id=str(w["ana"]))).json()
    assert out == {"done": 1, "skipped": {w["other"]["id"]: "assignee_out_of_scope"}}  # ana does not see Energia Nord
    a = _alarms(w["one"])
    assert a["lead"][1] == a["second"][1] == w["ana"] and _alarms(w["other"])["lead"][1] is None

    assert (await _bulk(client, w["one"], action="close", outcome="benign")).status_code == 422  # a note is required
    out = (await _bulk(client, w["one"], w["two"], action="close", outcome="benign", note="Planned test.")).json()
    assert out == {"done": 2, "skipped": {}}
    for case in (w["one"], w["two"]):
        a = _alarms(case)
        assert a["lead"][0] == a["second"][0] == a["repeat"][0] == "closed" and a["lead"][2] == a["second"][2] == "benign"
    again = (await _bulk(client, w["one"], action="close", outcome="benign", note="x")).json()
    assert again == {"done": 0, "skipped": {w["one"]["id"]: "case_closed"}}


async def test_a_case_is_acted_on_whole_or_not_at_all_and_only_in_scope(client):
    w = _world()
    with owner_conn() as c:  # an alarm of the case is a colleague's
        c.execute("UPDATE alarms SET owner_id = %s, state = 'acknowledged' WHERE id = %s", (w["ben"], w["one"]["second"]))
    await sign_in(client, "ana@acme.test")
    out = (await _bulk(client, w["one"], w["two"], w["other"], action="assign", user_id=str(w["ana"]))).json()
    assert out["done"] == 1 and set(out["skipped"]) == {w["one"]["id"], w["other"]["id"]}
    assert out["skipped"][w["one"]["id"]] == "ownership_conflict" and _alarms(w["one"])["lead"][1] is None
    assert _alarms(w["two"])["second"][1] == w["ana"]  # an analyst takes, without the right to assign to others
    out = (await _bulk(client, w["two"], action="assign", user_id=str(w["ben"]))).json()
    assert out["done"] == 0
    assert (await client.post("/api/v1/cases/bulk", json={"case_ids": [str(uuid.uuid4())], "action": "close",
                                                          "outcome": "benign", "note": "x"})).json()["done"] == 0
    await sign_in(client, "view@acme.test")
    assert (await _bulk(client, w["two"], action="close", outcome="benign", note="x")).status_code == 403


async def _act(client, case, **body):
    version = (await client.get(f"/api/v1/cases/{case['id']}")).json()["version"]
    return await client.post(f"/api/v1/cases/{case['id']}/actions", json={"version": version, **body})


async def test_the_case_page_acts_on_every_open_alarm_of_the_case(client):
    w = _world()
    await sign_in(client, "ana@acme.test")
    out = await _act(client, w["one"], action="take")
    a = _alarms(w["one"])
    assert out.status_code == 200 and out.json()["lead"]["state"] == "acknowledged", out.text
    assert a["lead"][:2] == a["second"][:2] == ("acknowledged", w["ana"])
    await _act(client, w["one"], action="state", state="escalated", note="")
    a = _alarms(w["one"])
    assert a["lead"][0] == a["second"][0] == "escalated"
    await _act(client, w["one"], action="release")
    a = _alarms(w["one"])
    assert a["lead"][1] is a["second"][1] is None
    stale = await client.post(f"/api/v1/cases/{w['one']['id']}/actions", json={
        "version": 0, "action": "close", "outcome": "benign", "note": "x"})
    assert stale.status_code == 409 and _alarms(w["one"])["lead"][0] != "closed"  # one may have joined unseen
    assert (await _act(client, w["one"], action="close", outcome="duplicate", note="x")).status_code == 422
    done = await _act(client, w["one"], action="close", outcome="benign", note="Planned work")
    a = _alarms(w["one"])
    assert done.status_code == 200 and a["lead"][0] == a["second"][0] == a["repeat"][0] == "closed", done.text
    assert done.json()["lead_alarm_id"] == str(w["one"]["lead"])  # the lead stays: its verdict is the case's
    assert (await _act(client, w["one"], action="take")).json()["error"]["code"] == "case_closed"


async def test_a_case_is_taken_with_a_colleague_s_alarm_left_to_them(client):
    w = _world()
    with owner_conn() as c:
        c.execute("UPDATE alarms SET owner_id = %s, state = 'acknowledged' WHERE id = %s", (w["ben"], w["one"]["second"]))
    await sign_in(client, "ana@acme.test")
    assert (await _act(client, w["one"], action="take")).status_code == 200
    a = _alarms(w["one"])
    assert a["lead"][1] == w["ana"] and a["second"][1] == w["ben"]
    refused = await _act(client, w["one"], action="close", outcome="benign", note="x")
    assert refused.json()["error"]["code"] == "not_owner" and _alarms(w["one"])["lead"][0] == "acknowledged"  # all or none


async def test_the_timeline_of_a_case_is_that_of_all_its_alarms(client):
    w = _world()
    await sign_in(client, "ana@acme.test")
    await _act(client, w["one"], action="take")
    rows = (await client.get(f"/api/v1/cases/{w['one']['id']}/journal")).json()
    taken = {r["alarm_id"] for r in rows if (r["details"] or {}).get("event") == "taken"}
    assert taken == {str(w["one"]["lead"]), str(w["one"]["second"])} and all("alarm_ref" in r for r in rows)
    assert (await client.get(f"/api/v1/cases/{w['other']['id']}/journal")).status_code == 404
