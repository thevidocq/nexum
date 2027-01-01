"""Regressions of the stabilization round: alarms, series, cases, stalled release."""

import asyncio
import datetime as dt
import uuid

from app.cases import chains, grouping
from app.cases.keys import full_key, short_key
from app.cases.membership import main_alarm
from app.connectors.base import Entity, NormalizedAlarm
from app.core.db import session_scope
from app.ingestion.store import PageResult, existing_for, store_page
from app.models import Alarm, Case, Connector
from app.services.stalled import release_stalled
from app.tuning import service as tuning
from tests.conftest import make_alarm, owner_conn, sign_in
from tests.test_case_grouping import NOW, _alarm, _case, _entity, _group, _row, _set, _world
from tests.test_cases import _detect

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
    assert case_id and _case(case_id, "main_alarm_id") == first
    await sign_in(client, "admin@acme.test")
    return w, first, w["alarm"], case_id


async def _goes_on_from(w, case_id):
    """The alarm the next investigation of the case would start from."""
    async with session_scope("tenant", w["tid"]) as db:
        return (await main_alarm(db, await db.get(Case, case_id))).id


async def _open_views(client, case_id):
    counts = (await client.get(f"{C}/counts")).json()
    listed = {v: [c["id"] for c in (await client.get(C, params={"view": v})).json()] for v in ("open", "to_verify")}
    return counts, listed


async def test_a_reopened_alarm_opens_its_case_again(client):
    w, first, second, case_id = await _two_in_a_case(client)
    await _close(client, first)
    await _close(client, second)
    r = await client.post(f"{A}/{second}/reopen", json={"note": "Seen again.", "version": _row(second, "version")})
    assert r.status_code == 200, r.text
    assert _case(case_id, "state") != "closed" and await _goes_on_from(w, case_id) == second


async def test_a_case_is_closed_with_its_last_alarm(client):
    w, first, second, case_id = await _two_in_a_case(client)
    await _close(client, first)
    assert _case(case_id, "state") != "closed" and await _goes_on_from(w, case_id) == second
    await _close(client, second)
    assert (_case(case_id, "state"), _case(case_id, "outcome")) == ("closed", "benign")


async def test_an_open_alarm_is_added_to_a_closed_case_only_by_reopening_it(client):
    w, first, second, case_id = await _two_in_a_case(client)
    await _close(client, first)
    await _close(client, second)
    new = _alarm(w, "Something else", account="m.rossi")
    body = {"alarm_id": str(new), "version": _case(case_id, "version")}
    r = await client.post(f"{C}/{case_id}/alarms", json=body)  # never as a side effect: its alarms would stay closed
    assert r.status_code == 409 and _case(case_id, "state") == "closed" and _row(new, "case_id") is None, r.text
    r = await client.post(f"{C}/{case_id}/alarms", json={**body, "reopen": True, "note": "One more"})
    assert r.status_code == 200, r.text
    assert _case(case_id, "state") != "closed" and "closed" not in {_row(x, "state") for x in (first, second, new)}


async def test_a_closed_case_that_takes_an_open_one_is_open(client):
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
    assert _case(case_id, "state") != "closed" and await _goes_on_from(w, case_id) == x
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


async def test_a_reopened_alarm_is_not_stalled_at_once(client):
    w = _world()
    await sign_in(client, "admin@acme.test")
    r = await client.post(f"{A}/{w['alarm']}/take")
    assert r.status_code == 200, r.text
    await _close(client, w["alarm"])
    long_ago = NOW - dt.timedelta(days=5)
    _set(w["alarm"], owner_active_at=long_ago, acknowledged_at=long_ago, closed_at=long_ago)
    r = await client.post(f"{A}/{w['alarm']}/reopen", json={"note": "Again.", "version": _row(w["alarm"], "version")})
    assert r.status_code == 200, r.text
    with owner_conn() as c:
        c.execute("UPDATE tenants SET stalled_release_hours = 24")
    async with session_scope("platform") as db:
        assert await release_stalled(db) == {"released": 0}
    assert _row(w["alarm"], "state") == "acknowledged"


async def test_an_alarm_that_takes_the_case_owner_is_not_stalled_at_once(client):
    w, first, second, case_id = await _two_in_a_case(client)
    assert (await client.post(f"{A}/{first}/take")).status_code == 200
    late = _alarm(w, "Later", hours_ago=0.2, account="a.ferri")
    with owner_conn() as c:
        other = c.execute("SELECT id FROM users WHERE email = 'lead@acme.test'").fetchone()[0]
        c.execute("UPDATE tenants SET stalled_release_hours = 24")
    long_ago = NOW - dt.timedelta(days=3)
    _set(late, state="acknowledged", owner_id=other, owner_active_at=long_ago, acknowledged_at=long_ago)
    await _group()
    assert _row(late, "owner_id") == _row(first, "owner_id")
    async with session_scope("platform") as db:
        assert await release_stalled(db) == {"released": 0}


async def test_a_long_series_stays_one_series(client):
    w = _world()
    first = _alarm(w, "Brute force", account="svc.scan")
    ids = [_alarm(w, "Brute force", account="svc.scan") for _ in range(25)]
    for i, a in enumerate([first, *ids]):
        _set(a, created_at=NOW + dt.timedelta(seconds=i))
    assert await _detect(w, ids) == 25


async def test_the_case_follows_the_severity_of_the_source(client):
    w = _world()
    a = _alarm(w, "Inbox rule", hours_ago=2, account="a.ferri")
    _set(w["alarm"], severity="low")
    _set(a, severity="low", external_id="s-1")
    await _group()
    case_id = _row(a, "case_id")
    assert _case(case_id, "severity") == "low"
    async with session_scope("tenant", w["tid"]) as db:
        k = await db.get(Connector, w["k"])
        rec = NormalizedAlarm(external_id="s-1", title="Inbox rule", source_severity="High",
                              source_updated_at=dt.datetime.now(dt.UTC) + dt.timedelta(minutes=1),
                              entities=[Entity(type="account", value="a.ferri")])
        await store_page(db, k, {}, [rec], await existing_for(db, k.id, ["s-1"]), None, PageResult())
        await db.commit()
    assert _row(a, "severity") == "high" and _case(case_id, "severity") == "high"


async def test_the_closing_note_reaches_the_investigation(client):
    w = _world()
    await sign_in(client, "admin@acme.test")
    old = _alarm(w, "Backup login")
    await _close(client, old, "false_positive")
    new = _alarm(w, "Backup login")
    async with session_scope("tenant", w["tid"]) as db:
        [known] = await tuning.known_false_positives(db, await db.get(Alarm, new), 90)
    assert known["closing_note"] == "Checked with the user."


async def test_a_long_title_is_proposed_for_tuning_once(client):
    w = _world()
    with owner_conn() as c:  # off by default
        c.execute("INSERT INTO ai_settings (id, level, tenant_id, data, version) VALUES (gen_random_uuid(), 'tenant', %s, %s, 1)",
                  (w["tid"], '{"tuning": {"enabled": true}}'))
    for _ in range(5):
        _set(make_alarm(w["tid"], w["bo"], w["k"], "T" * 400), state="closed", outcome="false_positive", closed_at=NOW)
    assert await tuning.scan() == {"rules": 1, "created": 1, "failed": 0}
    assert await tuning.scan() == {"rules": 1, "created": 0, "failed": 0}


async def test_two_analysts_closing_the_same_alarms_in_opposite_order(client):
    w = _world()
    await sign_in(client, "admin@acme.test")
    ids = [str(_alarm(w, f"Alarm {i}")) for i in range(30)]
    body = {"action": "close", "outcome": "benign", "note": "x"}
    for _ in range(3):
        a, b = await asyncio.gather(client.post(f"{A}/bulk", json={**body, "alarm_ids": ids}),
                                    client.post(f"{A}/bulk", json={**body, "alarm_ids": ids[::-1]}))
        assert (a.status_code, b.status_code) == (200, 200), (a.text, b.text)
    assert {_row(uuid.UUID(i), "state") for i in ids} == {"closed"}


async def test_an_alarm_closed_during_its_investigation_leaves_the_case_open(client):
    w = _world()
    other = _alarm(w, "Inbox rule", hours_ago=1, account="m.rossi")
    await sign_in(client, "admin@acme.test")
    await _close(client, w["alarm"])
    async with session_scope("tenant", w["tid"]) as db:
        case = await chains.propose(db, w["alarm"], {"chain": {"role": "x", "alarms": [{"alarm_id": str(other), "role": "y"}]}})
        await db.commit()
    assert _case(case.id, "state") == "new" and await _goes_on_from(w, case.id) == other


async def test_an_import_and_an_analyst_on_the_same_alarms_never_deadlock(client):
    w = _world()
    await sign_in(client, "admin@acme.test")
    ids = [_alarm(w, f"Alarm {i}") for i in range(30)]
    for i, a in enumerate(ids):
        _set(a, external_id=f"s-{i:02}")

    async def update(minute):
        async with session_scope("tenant", w["tid"]) as db:
            k = await db.get(Connector, w["k"])
            page = [NormalizedAlarm(external_id=f"s-{i:02}", title="T", source_severity="High",
                                    source_updated_at=dt.datetime.now(dt.UTC) + dt.timedelta(minutes=minute)) for i in range(30)]
            out = PageResult()
            await store_page(db, k, {}, page, await existing_for(db, k.id, [a.external_id for a in page]), None, out)
            await db.commit()
            return out.updated

    # The import in one order, the analyst in the other.
    body = {"action": "assign", "alarm_ids": [str(a) for a in ids[::-1]]}
    with owner_conn() as c:
        body["user_id"] = str(c.execute("SELECT id FROM users WHERE email = 'lead@acme.test'").fetchone()[0])
    for n in range(1, 4):
        updated, r = await asyncio.gather(update(n), client.post(f"{A}/bulk", json=body))
        assert updated == 30 and r.status_code == 200, r.text


async def test_the_case_follows_an_alarm_that_becomes_or_stops_being_a_duplicate(client):
    w, first, second, case_id = await _two_in_a_case(client)
    _set(second, severity="critical")
    third = _alarm(w, "Third", hours_ago=1, account="a.ferri")
    await _group()
    assert (_case(case_id, "alarm_count"), _case(case_id, "severity")) == (3, "critical")
    r = await client.post(f"{A}/{second}/close", json={"outcome": "duplicate", "note": "Same.", "duplicate_of": str(third),
                                                       "version": _row(second, "version")})
    assert r.status_code == 200, r.text
    assert (_case(case_id, "alarm_count"), _case(case_id, "severity")) == (2, "high")
    r = await client.post(f"{A}/{second}/reopen", json={"note": "It is not.", "version": _row(second, "version")})
    assert r.status_code == 200, r.text
    assert (_case(case_id, "alarm_count"), _case(case_id, "severity")) == (3, "critical")
    repeat = _alarm(w, "Third", hours_ago=1, account="a.ferri")
    assert await _detect(w, [repeat]) == 1 and _row(repeat, "case_id") == case_id
    r = await client.post(f"{A}/{repeat}/separate", json={"version": _row(repeat, "version")})
    assert r.status_code == 200, r.text
    assert _case(case_id, "alarm_count") == 4


async def test_the_band_counts_the_cases_to_verify_as_the_list(client):
    w, first, second, case_id = await _two_in_a_case(client)
    with owner_conn() as c:
        c.execute("UPDATE cases SET status = 'confirmed' WHERE id = %s", (case_id,))
    _set(second, case_status="to_verify")  # joined after the approval
    counts, listed = await _open_views(client, case_id)
    assert counts["to_verify"] == len(listed["to_verify"]) == 1
    assert (await client.get(f"{C}/trend")).json()["to_verify"] == 1


def test_the_stored_keys_of_an_entity_are_those_of_python():
    values = [("account", "ACME\\A.Ferri"), ("user", " a.ferri@Acme.it "), ("account", "x\\y\\z@k"),
              ("host", "BO-WS-1.corp.local"), ("device", "10.1.2.3"), ("host", "fe80::1"), ("mailbox", "Info@Acme.it"),
              ("ip", "8.8.8.8"),
              ("file", "C:\\Tmp\\A.exe")]
    w = _world()
    a = make_alarm(w["tid"], w["bo"], w["k"], "Keys")
    for typ, value in values:
        _entity(w["tid"], a, typ, value)
    with owner_conn() as c:
        rows = c.execute("SELECT type, value, key_full, key_short FROM alarm_entities WHERE alarm_id = %s", (a,)).fetchall()
    assert len(rows) == len(values)
    for typ, value, full, short in rows:
        assert full == full_key(typ, value)
        assert (short if short and len(short) >= 3 else None) == short_key(typ, value)


async def test_a_long_grouping_leaves_the_scheduler_to_its_other_jobs(client, monkeypatch):
    w = _world()
    _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    monkeypatch.setattr(grouping, "MAX_SECONDS", -1.0)
    assert (await _group())["checked"] == 0
    monkeypatch.setattr(grouping, "MAX_SECONDS", 15.0)
    assert (await _group())["checked"] == 2


async def test_the_problem_of_a_connector_ends_when_it_works_again_or_is_turned_off(client):
    from app.ingestion.schedule import check_stale
    from tests.sentinel_fake import FakeAzure
    from tests.test_ingestion import run

    w = _world()

    def still_open():
        with owner_conn() as c:
            return c.execute("SELECT count(*) FROM platform_events WHERE component = %s AND resolved_at IS NULL",
                             (f"connector:{w['k']}",)).fetchone()[0]

    async def switch(enabled):
        version = (await client.get(f"/api/v1/connectors/{w['k']}")).json()["version"]
        r = await client.patch(f"/api/v1/connectors/{w['k']}", json={"version": version, "enabled": enabled})
        assert r.status_code == 200, r.text

    with owner_conn() as c:
        c.execute("UPDATE connectors SET updated_at = now() - interval '2 hours'")
        c.execute("UPDATE organizations SET updated_at = now() - interval '2 hours'")
        c.execute("UPDATE tenants SET updated_at = now() - interval '2 hours'")
    assert (await check_stale())["stale"] == 1 and still_open() == 1
    await sign_in(client, "admin@acme.test")
    await switch(False)
    assert still_open() == 0
    await switch(True)
    with owner_conn() as c:  # one left open before this fix
        c.execute("INSERT INTO platform_events (tenant_id, component, severity, event, message) VALUES "
                  "(%s, %s, 'warning', 'connector.state.changed', 'x')", (w["tid"], f"connector:{w['k']}"))
    out = await run(w["k"], FakeAzure([]))
    assert out.status == "succeeded" and still_open() == 0


async def _case_of_six(client):
    w = _world()
    lead = _alarm(w, "First", hours_ago=2, account="a.ferri")
    rest = [w["alarm"], *[_alarm(w, f"Alarm {i}", hours_ago=1, account="a.ferri") for i in range(4)]]
    await _group()
    case_id = _row(lead, "case_id")
    assert case_id and _case(case_id, "main_alarm_id") == lead
    await sign_in(client, "admin@acme.test")
    return w, lead, rest, case_id


async def test_a_case_closed_from_a_selection_keeps_its_lead(client):
    close = {"action": "close", "outcome": "benign", "note": "x"}
    _, lead, _, case_id = await _case_of_six(client)
    r = await client.post(f"{C}/bulk", json={**close, "case_ids": [str(case_id)]})
    assert r.status_code == 200 and r.json()["done"] == 1, r.text
    assert _case(case_id, "main_alarm_id") == lead


async def test_a_case_whose_alarms_are_closed_from_a_selection_keeps_its_lead(client):
    close = {"action": "close", "outcome": "benign", "note": "x"}
    _, lead, rest, case_id = await _case_of_six(client)
    r = await client.post(f"{A}/bulk", json={**close, "alarm_ids": [str(a) for a in [lead, *rest]]})
    assert r.status_code == 200 and r.json()["done"] == 6, r.text
    assert _case(case_id, "main_alarm_id") == lead


async def _while_another_acts(w, alarm, request):
    """`request` while another analyst's transaction holds `alarm` and then writes its audit record."""
    with owner_conn() as c:
        c.autocommit = False
        c.execute("SELECT id FROM alarms WHERE id = %s FOR UPDATE", (alarm,))
        task = asyncio.create_task(request)
        await asyncio.sleep(1)  # the request is now waiting for the alarm

        def audit_and_commit():
            c.execute("SET LOCAL deadlock_timeout = '20s'")  # in a deadlock, the request is the one that fails
            c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"audit:{w['tid']}",))
            c.commit()

        await asyncio.to_thread(audit_and_commit)
        return await task


async def test_closing_a_case_while_another_acts_on_its_alarm_never_deadlocks(client):
    w, lead, rest, case_id = await _case_of_six(client)
    r = await _while_another_acts(w, max(rest), client.post(f"{C}/bulk", json={
        "action": "close", "outcome": "benign", "note": "x", "case_ids": [str(case_id)]}))
    assert r.status_code == 200 and r.json()["done"] == 1, r.text


async def test_closing_a_series_while_another_acts_on_its_occurrence_never_deadlocks(client):
    w = _world()
    await sign_in(client, "admin@acme.test")
    first = [_alarm(w, f"Series {i}", hours_ago=1, account=f"user.{i}") for i in range(2)]
    repeat = [_alarm(w, f"Series {i}", hours_ago=1, account=f"user.{i}") for i in range(2)]
    assert await _detect(w, repeat) == 2
    close = {"outcome": "benign", "note": "x"}
    r = await _while_another_acts(w, repeat[0], client.post(f"{A}/{first[0]}/close", json={
        **close, "version": _row(first[0], "version")}))
    assert r.status_code == 200 and _row(repeat[0], "state") == "closed", r.text
    r = await _while_another_acts(w, repeat[1], client.post(f"{A}/bulk", json={
        **close, "action": "close", "alarm_ids": [str(first[1])]}))
    assert r.status_code == 200 and _row(repeat[1], "state") == "closed", r.text
