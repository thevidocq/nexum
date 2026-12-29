"""A case of its own (docs/DESIGN.md): its state, owner, outcome and verdict are the case's, not those of one alarm."""

import uuid

from app.ai import standing
from app.core.db import session_scope
from app.models import AiRun
from tests.conftest import make_user, owner_conn, sign_in
from tests.test_case_analyses import Agent, _mixed, _runs, _start
from tests.test_case_grouping import _alarm, _case, _group, _row, _world
from tests.test_investigation import simulated  # noqa: F401  (fixture)

C = "/api/v1/cases"


async def _add_run(w, alarm, **values):
    rid = uuid.uuid4()
    async with session_scope("tenant", w["tid"]) as db:
        db.add(AiRun(**{"id": rid, "investigation_id": rid, "tenant_id": w["tid"], "organization_id": w["bo"], "alarm_id": alarm,
                        "mode": "llm", "trigger": "manual", "kind": "investigation", "status": "succeeded",
                        "requested_label": "x", "review_state": "awaiting",
                        "result": {"verdict": {"outcome": "benign", "confidence": 0.9}}, **values}))
        await db.commit()
    return rid


async def test_an_alarm_brings_its_verdict_to_a_case_that_has_none(client):
    w = _world()
    run = await _add_run(w, w["alarm"])
    other = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    await _group()
    case = _row(w["alarm"], "case_id")
    assert case and _row(other, "case_id") == case and _runs()[0]["case_id"] == case
    await sign_in(client, "admin@acme.test")
    page = (await client.get(f"{C}/{case}")).json()
    assert page["investigation"]["outcome"] == "benign" and page["investigation"]["review_state"] == "awaiting"
    [shown] = (await client.get(f"{C}/{case}/investigations")).json()
    assert (shown["id"], shown["alarm_id"], shown["case_id"]) == (str(run), str(w["alarm"]), str(case))


async def test_the_owner_and_the_verdict_stay_when_the_alarm_it_is_about_leaves(client):
    w = _world()
    me = make_user("own@acme.test", "soc_lead", w["tid"])
    for n in range(2):
        _alarm(w, f"Inbox rule {n}", hours_ago=1 + n, account="a.ferri")
    await _group()
    case = _row(w["alarm"], "case_id")
    main = _case(case, "main_alarm_id")
    await sign_in(client, "own@acme.test")
    r = await client.post(f"{C}/{case}/actions", json={"action": "take", "version": _case(case, "version")})
    assert r.status_code == 200 and r.json()["owner"]["id"] == str(me), r.text
    r = await client.post(f"{C}/{case}/alarms/{main}/detach", json={"version": _case(case, "version")})
    assert r.status_code == 200 and r.json()["owner"]["id"] == str(me) and r.json()["state"] == "acknowledged", r.text
    assert r.json()["main_alarm_id"] != str(main) and _row(main, "case_id") is None


async def test_a_case_that_ends_while_it_waits_for_its_analyses(client, simulated):  # noqa: F811
    """The case's run and the analysis of the same alarm are going on: the alarm alone is left with one."""
    from app.ai import engine
    w, a, case = await _mixed(client)
    lead = await _start(client, a["Travel"])
    assert await engine.run_analysis(lead, transport=Agent()) == "waiting"
    for name in ("Travel again", "Rule", "Rule again", "Ransomware"):
        r = await client.post(f"{C}/{case}/alarms/{a[name]}/detach", json={"version": _case(case, "version")})
        assert r.status_code in (200, 204), r.text
        if _row(a["Travel"], "case_id") is None:
            break
    assert _row(a["Travel"], "case_id") is None
    states = {r["id"]: (r["status"], r["error_code"]) for r in _runs() if r["alarm_id"] == a["Travel"]}
    assert states.pop(lead) == ("failed", "stopped") and list(states.values()) == [("queued", None)]


async def test_merged_cases_keep_one_verdict_each_alarm_its_own(client):
    w = _world()
    _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    x = _alarm(w, "X", hours_ago=1, account="m.rossi")
    _alarm(w, "Y", hours_ago=0.5, account="m.rossi")
    await _group()
    one, two = _row(w["alarm"], "case_id"), _row(x, "case_id")
    assert one and two and one != two
    first = await _add_run(w, w["alarm"], case_id=one)
    second = await _add_run(w, x, case_id=two)
    await sign_in(client, "admin@acme.test")
    r = await client.post(f"{C}/{one}/merge", json={"other_id": str(two), "version": _case(one, "version"),
                                                    "other_version": _case(two, "version")})
    assert r.status_code == 200, r.text
    runs = {r["id"]: (r["case_id"], r["review_state"]) for r in _runs()}
    assert runs == {first: (one, "awaiting"), second: (None, "in_case")}
    async with session_scope("tenant", w["tid"]) as db:
        assert (await standing.latest(db, case_id=one)).id == first
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM cases").fetchone()[0] == 1


async def _judged(client, w, a, case):
    """The case with its verdict, given after the investigation of each of its alarms."""
    from app.ai import engine
    lead = await _start(client, a["Travel"])
    assert await engine.run_analysis(lead, transport=Agent()) == "waiting"
    for r in _runs("r.trigger = 'case'"):
        await engine.run_analysis(r["id"], transport=Agent())
    assert await engine.run_analysis(lead, transport=Agent()) == "succeeded"
    return lead


async def _take_out(client, case, alarm):
    r = await client.post(f"{C}/{case}/alarms/{alarm}/detach", json={"version": _case(case, "version")})
    assert r.status_code == 200, r.text
    return r.json()


async def test_the_main_alarm_leaves_with_its_own_investigation(client, simulated):  # noqa: F811
    """The verdict on several alarms stays with the case, superseded; the alarm has the investigation made of it alone."""
    w, a, case = await _mixed(client)
    lead = await _judged(client, w, a, case)
    main = _case(case, "main_alarm_id")
    page = await _take_out(client, case, main)
    assert page["investigation"]["review_state"] == "superseded" and page["main_alarm_id"] != str(main)
    runs = {r["id"]: r for r in _runs()}
    assert (runs[lead]["review_state"], runs[lead]["case_id"]) == ("superseded", case)
    [own] = [r for r in runs.values() if r["alarm_id"] == main and r["id"] != lead]
    assert own["trigger"] == "case" and own["review_state"] == "awaiting"
    shown = (await client.get(f"/api/v1/alarms/{main}")).json()
    assert shown["case"] is None
    async with session_scope("tenant", w["tid"]) as db:
        assert (await standing.latest(db, main)).id == own["id"]
    r = await client.post(f"/api/v1/alarms/{main}/investigations/{lead}/approve", json={"version": runs[lead]["version"]})
    assert r.status_code == 409, r.text  # nothing is decided on it any more


async def test_a_new_verdict_starts_where_investigations_start_on_their_own(client, simulated):  # noqa: F811
    w, a, case = await _mixed(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", headers={"X-Nexum-Client": "web"}, json={
        "version": t["version"], "sections": {
            "automatic": {**t["effective"]["automatic"], "enabled": True, "min_severity": "low"}}})
    assert r.status_code == 200, r.text
    lead = await _judged(client, w, a, case)
    main = _case(case, "main_alarm_id")
    await _take_out(client, case, main)
    [new] = [r for r in _runs("r.case_id IS NOT NULL") if r["id"] != lead]
    assert (new["status"], new["trigger"], new["alarm_id"]) == ("queued", "automatic", _case(case, "main_alarm_id"))
    assert new["alarm_id"] != main


async def test_another_alarm_taken_out_leaves_the_verdict_as_it_is(client, simulated):  # noqa: F811
    w, a, case = await _mixed(client)
    await _judged(client, w, a, case)
    other = next(x for x in (a["Rule again"], a["Travel again"]) if x != _case(case, "main_alarm_id"))
    page = await _take_out(client, case, other)
    assert page["investigation"]["review_state"] == "awaiting"


async def test_an_approved_case_stays_with_the_one_alarm_it_is_about(client, simulated):  # noqa: F811
    """It is the record of the decision: closed with its verdict, not dissolved as one nobody decided."""
    w, a, case = await _mixed(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", headers={"X-Nexum-Client": "web"}, json={
        "version": t["version"], "sections": {"guardrails": {**t["effective"]["guardrails"], "close_on_approval": "nexum"}}})
    assert r.status_code == 200, r.text
    lead = await _judged(client, w, a, case)
    main = _case(case, "main_alarm_id")
    page = (await client.get(f"{C}/{case}")).json()
    out = [x["id"] for x in page["alarms"] if x["id"] != str(main) and not x["duplicate_of"]]
    [run] = [x for x in _runs() if x["id"] == lead]
    r = await client.post(f"/api/v1/alarms/{main}/investigations/{lead}/approve",
                          json={"version": run["version"], "case_alarms": [], "case_alarms_out": out})
    assert r.status_code == 204, r.text
    r = await client.get(f"{C}/{case}")
    assert r.status_code == 200, r.text
    page = r.json()
    assert [x["id"] for x in page["alarms"]] == [str(main)] and page["alarm_count"] == 1
    assert (page["status"], page["state"], page["outcome"]) == ("confirmed", "closed", "true_positive_malicious")
    assert page["investigation"]["review_state"] == "approved"
    assert all(_row(uuid.UUID(x), "case_id") != case for x in out)
