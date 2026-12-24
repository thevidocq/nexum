"""Regressions of the stabilization round: alarms, series, cases, stalled release."""


from app.cases import chains
from app.core.db import session_scope
from tests.conftest import sign_in
from tests.test_case_grouping import _alarm, _case, _group, _row, _world

A = "/api/v1/alarms"
C = "/api/v1/cases"


async def _close(client, alarm, outcome="benign"):
    r = await client.post(f"{A}/{alarm}/close", json={"outcome": outcome, "note": "Checked with the user.",
                                                      "version": _row(alarm, "version")})
    assert r.status_code == 200, r.text


async def _two_in_a_case(client):
    w = _world()
    first = _alarm(w, "Inbox rule", hours_ago=2, account="a.ferri")
    await _group()
    case_id = _row(w["alarm"], "case_id")
    assert case_id and _case(case_id, "lead_alarm_id") == first
    await sign_in(client, "admin@acme.test")
    return w, first, w["alarm"], case_id


async def _open_views(client, case_id):
    counts = (await client.get(f"{C}/counts")).json()
    listed = {v: [c["id"] for c in (await client.get(C, params={"view": v})).json()] for v in ("open", "to_verify")}
    return counts, listed


async def test_a_reopened_alarm_leads_a_case_whose_lead_is_closed(client):
    w, first, second, case_id = await _two_in_a_case(client)
    await _close(client, first)
    await _close(client, second)
    r = await client.post(f"{A}/{second}/reopen", json={"note": "Seen again.", "version": _row(second, "version")})
    assert r.status_code == 200, r.text
    assert _case(case_id, "lead_alarm_id") == second


async def test_the_last_alarm_closed_still_leads_its_case(client):
    w, first, second, case_id = await _two_in_a_case(client)
    await _close(client, first)
    assert _case(case_id, "lead_alarm_id") == second
    await _close(client, second)
    assert _case(case_id, "lead_alarm_id") == second


async def test_an_open_alarm_added_to_a_closed_case_leads_it(client):
    w, first, second, case_id = await _two_in_a_case(client)
    await _close(client, first)
    await _close(client, second)
    new = _alarm(w, "Something else", account="m.rossi")
    r = await client.post(f"{C}/{case_id}/alarms", json={"alarm_id": str(new), "version": _case(case_id, "version")})
    assert r.status_code == 200, r.text
    assert _case(case_id, "lead_alarm_id") == new


async def test_a_closed_case_that_takes_an_open_one_is_led_by_an_open_alarm(client):
    w, first, second, case_id = await _two_in_a_case(client)
    await _close(client, first)
    await _close(client, second)
    x, y = _alarm(w, "X", hours_ago=1, account="m.rossi"), _alarm(w, "Y", hours_ago=0.5, account="m.rossi")
    await _group()
    other = _row(x, "case_id")
    assert other and _row(y, "case_id") == other
    r = await client.post(f"{C}/{case_id}/merge", json={"other_id": str(other), "version": _case(case_id, "version"),
                                                        "other_version": _case(other, "version")})
    assert r.status_code == 200, r.text
    assert _case(case_id, "lead_alarm_id") == x
    counts, listed = await _open_views(client, case_id)
    assert listed["to_verify"] == [str(case_id)]
    assert _case(case_id, "reason") == "manual"


async def test_taking_an_alarm_out_makes_the_case_manual(client):
    w, first, second, case_id = await _two_in_a_case(client)
    _alarm(w, "Third", hours_ago=1, account="a.ferri")
    await _group()
    r = await client.post(f"{C}/{case_id}/alarms/{second}/detach", json={"version": _case(case_id, "version")})
    assert r.status_code == 200, r.text
    assert r.json()["reason"] == "manual" and _case(case_id, "reason") == "manual"


async def test_an_alarm_closed_during_its_investigation_leads_no_case(client):
    w = _world()
    other = _alarm(w, "Inbox rule", hours_ago=1, account="m.rossi")
    await sign_in(client, "admin@acme.test")
    await _close(client, w["alarm"])
    async with session_scope("tenant", w["tid"]) as db:
        case = await chains.propose(db, w["alarm"], {"chain": {"role": "x", "alarms": [{"alarm_id": str(other), "role": "y"}]}})
        await db.commit()
    assert _case(case.id, "lead_alarm_id") == other
