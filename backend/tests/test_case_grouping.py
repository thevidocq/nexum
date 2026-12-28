"""Cases grouped at arrival and confirmed by the analyst (docs/DESIGN.md, *Cases: grouped at arrival*): grouping by
entity and event time, linked and reopened cases, caps, merge proposals, owner, the case's investigation runs, and
the approval that confirms or takes out each alarm."""

import datetime as dt
import uuid

from app.ai import runs
from app.cases import case_runs, chains, grouping
from app.core.db import session_scope
from app.models import AiRun, Alarm, Case
from tests.conftest import case_as_lead, make_alarm, make_organization, make_user, owner_conn, sign_in
from tests.test_ai import world

H = {"X-Nexum-Client": "web"}
NOW = dt.datetime.now(dt.UTC)


def _entity(tid, alarm, typ, value):
    with owner_conn() as c:
        c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)", (tid, alarm, typ, value))


def _set(alarm, **values):
    cols = ", ".join(f"{k} = %s" for k in values)
    with owner_conn() as c:
        c.execute(f"UPDATE alarms SET {cols} WHERE id = %s", (*values.values(), alarm))  # noqa: S608 - fixed keys


def _row(alarm, column):
    with owner_conn() as c:
        return c.execute(f"SELECT {column} FROM alarms WHERE id = %s", (alarm,)).fetchone()[0]  # noqa: S608


def _case(case_id, column):
    with owner_conn() as c:
        return c.execute(f"SELECT {column} FROM cases WHERE id = %s", (case_id,)).fetchone()[0]  # noqa: S608


def _alarm(w, title, hours_ago=0.0, **entities):
    """A new alarm (not yet looked at by the grouping) with its events `hours_ago`, and its entities."""
    a = make_alarm(w["tid"], w["bo"], w["k"], title)
    _set(a, first_event_at=NOW - dt.timedelta(hours=hours_ago), grouping_checked_at=None)
    for typ, value in entities.items():
        _entity(w["tid"], a, typ, value)
    return a


def _world():
    """The test world's first alarm (account a.ferri, host BO-WS-0114, IPs), with its events now, not yet grouped."""
    w = world()
    _set(w["alarm"], first_event_at=NOW, grouping_checked_at=None)
    return w


async def _group():
    async with session_scope("platform") as db:
        return await grouping.run(db)


async def _settings(client, **correlation):
    t = (await client.get("/api/v1/ai/settings")).json()
    sections = {"correlation": {**t["effective"]["correlation"], **correlation}} if correlation else {}
    return t, sections


async def test_alarms_sharing_an_entity_form_a_case_to_verify(client):
    w = _world()
    sam = _alarm(w, "Kerberos ticket", hours_ago=2, account="BANCAORIZZONTE\\a.ferri")
    far_ip = _alarm(w, "Proxy block", hours_ago=10, ip="185.220.101.4")  # the IP counts only within 6 hours
    other = _alarm(w, "Unrelated", hours_ago=1, account="m.rossi@bancaorizzonte.it")
    out = await _group()
    assert out["checked"] == 4 and out["grouped"] == 1
    case_id = _row(w["alarm"], "case_id")
    assert case_id and _row(sam, "case_id") == case_id
    assert _row(far_ip, "case_id") is None and _row(other, "case_id") is None
    assert _case(case_id, "status") == "to_verify" and _case(case_id, "reason") == "grouping"
    assert _case(case_id, "main_alarm_id") == sam  # the earliest by event time leads
    assert _row(sam, "case_status") == "to_verify" and _row(w["alarm"], "case_status") == "to_verify"
    assert _row(far_ip, "grouping_checked_at") is not None  # looked at once
    near_ip = _alarm(w, "Proxy block again", hours_ago=1, ip="185.220.101.4")
    await _group()
    assert _row(near_ip, "case_id") == case_id and _case(case_id, "alarm_count") == 3


async def test_a_host_busy_over_the_week_still_groups_and_a_hub_of_the_day_does_not(client):
    w = _world()
    for i in range(20):  # over the threshold in the week, none within the idle time
        _set(_alarm(w, f"Old {i}", hours_ago=30 + i * 5, host="BO-WS-0114"), grouping_checked_at=NOW)
    near = _alarm(w, "Audit policy", hours_ago=3, host="BO-WS-0114")
    await _group()
    case_id = _row(w["alarm"], "case_id")
    assert case_id and _row(near, "case_id") == case_id

    for i in range(16):  # a gateway: over the threshold within hours
        _set(_alarm(w, f"Gateway {i}", hours_ago=i / 4, host="BO-GW-01"), grouping_checked_at=NOW)
    gateway = _alarm(w, "Gateway again", host="BO-GW-01")
    await _group()
    assert _row(gateway, "case_id") is None


async def test_an_alarm_joins_an_open_case_or_a_case_continues_it(client):
    w = _world()
    first = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri@bancaorizzonte.it")
    await _group()
    case_id = _row(w["alarm"], "case_id")
    assert _row(first, "case_id") == case_id
    late = _alarm(w, "Token theft", hours_ago=-30, account="a.ferri")  # 30 hours after the case's last alarm
    await _group()
    assert _row(late, "case_id") is None and _row(late, "follows_case_id") == case_id  # one alarm is no case
    await sign_in(client, "admin@acme.test")
    assert (await client.get(f"/api/v1/alarms/{late}")).json()["follows"]["id"] == str(case_id)
    other = _alarm(w, "Mailbox export", hours_ago=-31, account="a.ferri")
    await _group()
    linked = _row(late, "case_id")
    assert linked and linked != case_id and _row(other, "case_id") == linked and _case(linked, "continues_case_id") == case_id
    assert _case(linked, "status") == "to_verify" and _case(linked, "alarm_count") == 2
    assert _row(late, "follows_case_id") is None
    # Taken apart, what is left is an alarm again, and still follows the first case.
    r = await client.post(f"/api/v1/cases/{linked}/alarms/{other}/detach", json={"version": _case(linked, "version")}, headers=H)
    assert r.status_code == 200 and r.json() == {"dissolved": True}
    assert _row(late, "case_id") is None and _row(late, "follows_case_id") == case_id


async def test_the_case_says_what_an_approval_updates(client):
    w = _world()
    _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    await _group()
    await sign_in(client, "admin@acme.test")
    url = f"/api/v1/cases/{_row(w['alarm'], 'case_id')}"
    case = (await client.get(url)).json()
    assert case["applies_verdict"] is True and case["one_source"] is True
    t, sections = await _settings(client, apply_verdict_to_case=False)
    assert (await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": sections},
                               headers=H)).status_code == 200
    assert (await client.get(url)).json()["applies_verdict"] is False


async def test_a_closed_case_is_continued_or_reopened(client):
    w = _world()
    first = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri@bancaorizzonte.it")
    await _group()
    case_id = _row(w["alarm"], "case_id")
    for a in (w["alarm"], first):
        _set(a, state="closed", outcome="benign", closed_at=NOW)
    again = _alarm(w, "Sign-in again", hours_ago=-1, account="a.ferri")
    await _group()
    assert _row(again, "case_id") is None and _row(again, "follows_case_id") == case_id

    await sign_in(client, "admin@acme.test")
    t, sections = await _settings(client, closed_case="reopen")
    assert (await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": sections},
                               headers=H)).status_code == 200
    _set(again, state="closed", outcome="benign", closed_at=NOW)
    third = _alarm(w, "Sign-in once more", hours_ago=-2, host="BO-WS-0114.corp.local")
    await _group()
    assert _row(third, "case_id") == case_id  # reopens the closed case it matches
    assert _case(_row(third, "case_id"), "status") == "to_verify"


async def test_a_full_case_is_continued(client):
    w = _world()
    await sign_in(client, "admin@acme.test")
    assert (await client.patch("/api/v1/guardrails/max_alarms", json={"version": 0, "value": 2}, headers=H)).status_code == 200
    second = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    third = _alarm(w, "Token theft", hours_ago=0.5, account="a.ferri")
    await _group()
    case_id = _row(w["alarm"], "case_id")
    inside, outside = (second, third) if _row(second, "case_id") == case_id else (third, second)
    assert _row(inside, "case_id") == case_id and _case(case_id, "alarm_count") == 2
    assert _row(outside, "case_id") is None and _row(outside, "follows_case_id") == case_id


async def test_an_alarm_matching_two_cases_joins_one_and_merging_is_proposed(client):
    w = _world()
    by_host = _alarm(w, "Malware on the workstation", hours_ago=3, host="BO-WS-0114")
    await _group()
    case_a = _row(w["alarm"], "case_id")
    lone = make_alarm(w["tid"], w["bo"], w["k"], "Sign-in of m.rossi")
    _set(lone, first_event_at=NOW - dt.timedelta(hours=2))
    _entity(w["tid"], lone, "account", "m.rossi@bancaorizzonte.it")
    other = _alarm(w, "MFA fatigue m.rossi", hours_ago=2, account="m.rossi")
    await _group()
    case_b = _row(other, "case_id")
    assert case_b and case_b != case_a and _row(by_host, "case_id") == case_a
    both = _alarm(w, "Lateral movement", hours_ago=1, host="BO-WS-0114", account="m.rossi@bancaorizzonte.it")
    _entity(w["tid"], both, "user", "M.Rossi")
    await _group()
    joined = _row(both, "case_id")
    assert joined in (case_a, case_b)
    await sign_in(client, "admin@acme.test")
    detail = (await client.get(f"/api/v1/cases/{joined}")).json()
    [proposal] = detail["merge_proposals"]
    assert proposal["case_id"] == str(case_b if joined == case_a else case_a)
    assert (await client.post(f"/api/v1/cases/{joined}/merge-proposals/{proposal['id']}/dismiss",
                              headers=H)).status_code == 204
    assert (await client.get(f"/api/v1/cases/{joined}")).json()["merge_proposals"] == []


async def test_a_joining_alarm_takes_the_case_owner(client):
    w = _world()
    owner = make_user("ana@acme.test", "analyst", w["tid"], mfa_required=False)
    other_owner = make_user("bob@acme.test", "analyst", w["tid"], mfa_required=False)
    first = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    await _group()
    case_id = _row(w["alarm"], "case_id")
    _set(_case(case_id, "main_alarm_id"), owner_id=owner, state="acknowledged", acknowledged_at=NOW)
    case_as_lead(case_id)
    taken = _alarm(w, "Token theft", hours_ago=0.5, account="a.ferri@bancaorizzonte.it")
    _set(taken, owner_id=other_owner, state="acknowledged", acknowledged_at=NOW)
    await _group()
    assert _row(taken, "case_id") == case_id and _row(taken, "owner_id") == owner == _row(first, "owner_id")
    with owner_conn() as c:
        events = [r[0] for r in c.execute("SELECT details->>'event' FROM journal_entries WHERE alarm_id = %s",
                                          (taken,)).fetchall()]
    assert "owner_from_case" in events
    assert _row(first, "case_id") == case_id


async def test_the_case_investigation_runs_once_and_follows_up_what_arrived_meanwhile(client):
    w = _world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    assert (await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "low"}}}, headers=H)).status_code == 200
    first = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    out = await _group()
    case_id = _row(w["alarm"], "case_id")
    lead = _case(case_id, "main_alarm_id")
    assert out["investigations"] == 1
    with owner_conn() as c:
        [(run_id, alarm_id, question)] = c.execute("SELECT id, alarm_id, question FROM ai_runs").fetchall()
    assert alarm_id == lead and question is None  # a new investigation of the lead
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["queued"] == 0  # the other alarm of the case is not investigated alone
    second = _alarm(w, "Token theft", hours_ago=0.5, account="a.ferri")
    assert (await _group())["investigations"] == 0  # one is queued: never two runs on one case
    # The run ends having assessed the alarms it saw; the one that arrived meanwhile gets one follow-up.
    seen = [str(a) for a in (w["alarm"], first) if a != lead]
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'succeeded', finished_at = now(), review_state = 'awaiting', "
                  "result = %s WHERE id = %s",
                  (__import__("json").dumps({"verdict": {"chain": {"alarms": [], "assessed": seen}}}), run_id))
    async with session_scope("tenant", w["tid"]) as db:
        # A verdict waiting for the analyst is never replaced: the new alarm waits for the decision.
        assert await case_runs.after_run(db, await db.get(AiRun, run_id)) is None
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET review_state = 'approved' WHERE id = %s", (run_id,))
    async with session_scope("tenant", w["tid"]) as db:
        follow = await case_runs.after_decision(db, case_id)
        await db.commit()
    assert follow is not None
    with owner_conn() as c:
        question = c.execute("SELECT question FROM ai_runs WHERE id = %s", (follow,)).fetchone()[0]
    assert _row(second, "external_ref") in question


async def test_approval_confirms_the_case_and_takes_out_what_the_verdict_left_out(client):
    w = _world()
    belongs = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    unrelated = _alarm(w, "Printer error", hours_ago=0.8, host="BO-WS-0114")
    await _group()
    case_id = _row(w["alarm"], "case_id")
    lead = _case(case_id, "main_alarm_id")
    later = _alarm(w, "Token theft", hours_ago=0.2, account="a.ferri")
    await _group()
    assert _row(later, "case_id") == case_id
    pending = [a for a in (w["alarm"], belongs, unrelated) if a != lead]
    verdict = {"chain": {"alarms": [{"alarm_id": str(a)} for a in pending if a != unrelated],
                         "assessed": [str(a) for a in pending]}}
    async with session_scope("tenant", w["tid"]) as db:
        confirmed = await chains.confirm(db, await db.get(Alarm, lead), case_id, verdict, "Ana")
        await db.commit()
    assert {a.id for a in confirmed} == {a for a in pending if a != unrelated}
    assert _case(case_id, "status") == "confirmed" and _row(lead, "case_status") == "confirmed"
    assert _row(unrelated, "case_id") is None  # taken out, never back automatically
    assert _row(later, "case_status") == "to_verify"  # arrived after the investigation: still to verify
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM case_exclusions WHERE alarm_id = %s", (unrelated,)).fetchone()[0] == 1
    async with session_scope("tenant", w["tid"]) as db:
        found = await chains.candidates(db, await db.get(Alarm, lead))
    assert str(unrelated) not in {c["alarm_id"] for c in found}
    assert {c["alarm_id"] for c in found if c["in_this_case"]} == {str(later)}


async def test_the_analyst_chooses_the_case_alarms_at_approval(client):
    w = _world()
    a1 = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    a2 = _alarm(w, "Token theft", hours_ago=0.5, account="a.ferri")
    await _group()
    case_id = _row(w["alarm"], "case_id")
    lead = _case(case_id, "main_alarm_id")
    others = [a for a in (w["alarm"], a1, a2) if a != lead]
    verdict = {"chain": {"alarms": [{"alarm_id": str(a)} for a in others], "assessed": [str(a) for a in others]}}
    later = _alarm(w, "Mailbox export", hours_ago=0.1, account="a.ferri")
    await _group()
    assert _row(later, "case_id") == case_id
    async with session_scope("tenant", w["tid"]) as db:
        await chains.confirm(db, await db.get(Alarm, lead), case_id, verdict, "Ana", chosen=[others[0]], dropped=[others[1]])
        await db.commit()
    assert _row(others[0], "case_status") == "confirmed" and _row(others[1], "case_id") is None
    assert _row(later, "case_status") == "to_verify"  # not assessed and not chosen: stays to verify


async def test_duplicates_and_cases_use_the_event_time(client):
    w = _world()
    _set(w["alarm"], rule_name="Impossible travel")
    old = _alarm(w, "Impossible travel", hours_ago=72, account="a.ferri@bancaorizzonte.it")  # imported now
    _set(old, rule_name="Impossible travel", grouping_checked_at=NOW)
    from app.cases import duplicates
    from app.models import Connector
    async with session_scope("tenant", w["tid"]) as db:
        assert await duplicates.detect(db, await db.get(Connector, w["k"]), [old]) == 0  # 3 days apart: no duplicate
        await db.commit()
    await _group()
    assert _row(w["alarm"], "case_id") is None  # 72 hours: outside the idle time


async def test_correlation_settings_are_validated(client):
    world()
    await sign_in(client, "admin@acme.test")
    t, sections = await _settings(client, max_age_days=31)
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": sections}, headers=H)
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "max_age_days"
    t, sections = await _settings(client, group_entities=["account", "process"])
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": sections}, headers=H)
    assert r.status_code == 422
    t, sections = await _settings(client, group_entities=["host"], closed_case="reopen", idle_hours=12)
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": sections}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["effective"]["correlation"]["group_entities"] == ["host"]


async def test_grouping_off_leaves_alarms_alone(client):
    w = _world()
    await sign_in(client, "admin@acme.test")
    t, sections = await _settings(client, grouping=False)
    assert (await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": sections},
                               headers=H)).status_code == 200
    a = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    await _group()
    assert _row(a, "case_id") is None and _row(w["alarm"], "case_id") is None
    async with session_scope("tenant", w["tid"]) as db:
        assert await db.scalar(__import__("sqlalchemy").select(Case.id)) is None
    assert uuid.UUID(str(w["alarm"]))


async def test_case_queue_filters_and_trend(client):
    w = _world()
    _alarm(w, "Kerberos ticket", hours_ago=2, account="BANCAORIZZONTE\\a.ferri")
    other_org = make_organization(w["tid"], "Energia Nord")
    await _group()
    await sign_in(client, "admin@acme.test")
    case = (await client.get("/api/v1/cases", params={"view": "all"})).json()[0]
    sev = case["severity"]
    # severity filter
    same = (await client.get("/api/v1/cases", params={"view": "all", "severity": sev})).json()
    assert any(c["id"] == case["id"] for c in same)
    other = next(x for x in ("critical", "high", "medium", "low") if x != sev)
    miss = (await client.get("/api/v1/cases", params={"view": "all", "severity": other})).json()
    assert all(c["id"] != case["id"] for c in miss)
    # search: by the case number and by a subject substring; gibberish finds nothing
    assert len((await client.get("/api/v1/cases", params={"view": "all", "q": f"CASE-{case['number']}"})).json()) == 1
    assert len((await client.get("/api/v1/cases", params={"view": "all", "q": "ferri"})).json()) >= 1
    assert (await client.get("/api/v1/cases", params={"view": "all", "q": "zzzzzz-nope"})).json() == []
    # organization filter: a different org returns nothing
    assert (await client.get("/api/v1/cases", params={"view": "all", "organization_id": str(other_org)})).json() == []
    assert len((await client.get("/api/v1/cases", params={"view": "all", "organization_id": str(w["bo"])})).json()) == 1
    # time range: a future start hides it; an open end keeps it
    from datetime import UTC, datetime, timedelta
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    assert (await client.get("/api/v1/cases", params={"view": "all", "from": future})).json() == []
    # bad range rejected
    assert (await client.get("/api/v1/cases", params={"view": "all", "from": "2026-01-01T00:00:00"})).status_code == 422
    # trend
    tr = (await client.get("/api/v1/cases/trend")).json()
    assert sum(tr["open_by_severity"].values()) >= 1 and tr["to_verify"] >= 1


async def test_the_list_sorts_filters_and_counts_as_the_alarm_queue(client):
    w = _world()
    _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    _alarm(w, "Port scan", hours_ago=1, host="BO-SRV-09")
    _alarm(w, "Audit policy", hours_ago=2, host="BO-SRV-09")
    await _group()
    first, second = _row(w["alarm"], "case_id"), None
    with owner_conn() as c:
        second = c.execute("SELECT id FROM cases WHERE id <> %s", (first,)).fetchone()[0]
        c.execute("UPDATE cases SET severity = 'critical', created_at = now() - interval '5 hours' WHERE id = %s", (first,))
        c.execute("UPDATE cases SET severity = 'low', created_at = now() WHERE id = %s", (second,))
    await sign_in(client, "admin@acme.test")

    async def ids(**params):
        return [x["id"] for x in (await client.get("/api/v1/cases", params=params)).json()]

    assert await ids() == [str(first), str(second)]  # by severity
    assert await ids(sort="newest") == await ids(sort="age") == [str(second), str(first)]
    assert await ids(sort="severity") == await ids(sort="-id") == [str(second), str(first)] == (await ids(sort="id"))[::-1]
    names = {c["id"]: c["subjects"][0].lower() for c in (await client.get("/api/v1/cases")).json()}
    assert [names[i] for i in await ids(sort="title")] == sorted(names.values())
    assert await ids(sort="-title") == (await ids(sort="title"))[::-1]
    for column in ("composition", "verdict", "state", "owner"):
        assert len(await ids(sort=column)) == len(await ids(sort=f"-{column}")) == 2
    assert await ids(connector_id=str(w["k"])) == [str(first), str(second)]
    assert await ids(connector_id=str(uuid.uuid4())) == []
    sev = (await client.get("/api/v1/cases/severity-counts", params={"severity": "low"})).json()
    assert sev == {"critical": 1, "high": 0, "medium": 0, "low": 1}  # whatever the severity chosen
    counts = (await client.get("/api/v1/cases/counts")).json()
    assert counts["open"] == 2 and counts["all"] == 2
    low = (await client.get("/api/v1/cases/counts", params={"severity": "low"})).json()
    assert low["open"] == low["all"] == 1  # the menu follows the filters
    trend = (await client.get("/api/v1/cases/trend")).json()
    assert len(trend["opened_by_hour"]) == 24 and sum(trend["opened_by_hour"]) == trend["opened_24h"] == 2


async def test_a_host_joins_alarms_only_within_its_own_window(client):
    """A server is in the alarms of many people: ten hours apart it says nothing, and never chains them into one case. The
    account still joins them, also when the case has gone on for days."""
    w = _world()
    first = _alarm(w, "Audit policy", hours_ago=20, host="BO-FS02", account="l.greco@bancaorizzonte.it")
    near = _alarm(w, "Port scan", hours_ago=16, host="BO-FS02")
    far = _alarm(w, "Unsigned binary", hours_ago=9, host="BO-FS02")
    same = _alarm(w, "Mass download", hours_ago=2, account="l.greco@bancaorizzonte.it")
    await _group()
    case_id = _row(first, "case_id")
    assert case_id and _row(near, "case_id") == _row(same, "case_id") == case_id and _row(far, "case_id") is None


async def test_an_alarm_joins_by_what_is_near_it_not_by_the_oldest_alarm_of_the_case(client):
    w = _world()
    ids = [_alarm(w, f"Step {n}", hours_ago=60 - n * 20, account="l.greco@bancaorizzonte.it", host=f"BO-WS-010{n}")
           for n in range(3)]
    await _group()
    assert len({_row(i, "case_id") for i in ids}) == 1  # each within the idle time of the one before
    late = _alarm(w, "Audit policy", hours_ago=1, host="BO-WS-0100")  # shares only the host of three days ago
    await _group()
    assert _row(late, "case_id") is None
