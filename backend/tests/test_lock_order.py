"""No deadlock between an analyst and what works on many alarms: alarms are locked in one order, all of them before the
first audit record (app/cases/locks.py). Each test holds an alarm in one transaction, as an analyst's action does, lets
the other side run into it, then writes the analyst's audit record."""

import asyncio
import datetime as dt

from sqlalchemy import text

from app.cases import duplicates, grouping
from app.connectors.base import Entity, NormalizedAlarm
from app.core.db import session_scope
from app.ingestion.store import PageResult, existing_for, store_page
from app.models import Alarm, Connector
from app.services import alarms, audit
from app.services.context import system_actor
from app.services.stalled import release_stalled
from tests.conftest import owner_conn, sign_in
from tests.test_case_grouping import NOW, _alarm, _case, _group, _row, _set, _world


async def _meanwhile(w, alarm_id, other):
    """The analyst's transaction on `alarm_id`, begun before `other` and ended after it got as far as it can."""
    async with session_scope("tenant", w["tid"]) as db:
        alarm = await db.get(Alarm, alarm_id)
        await alarms._guarded_update(db, alarm, alarm.version, {"owner_active_at": NOW})
        task = asyncio.create_task(other)
        await asyncio.wait([task], timeout=0.7)
        await audit.record(db, system_actor(), "alarm.state.changed", tenant_id=w["tid"], target_type="alarm",
                           target_id=alarm_id)
        await db.commit()
    return await task


async def test_a_release_of_stalled_alarms(client):
    w = _world()
    ids = [w["alarm"], *(_alarm(w, f"Alarm {i}") for i in range(5))]
    with owner_conn() as c:
        c.execute("UPDATE tenants SET stalled_release_hours = 1")
        owner = c.execute("SELECT id FROM users WHERE email = 'lead@acme.test'").fetchone()[0]
    for a in ids:
        _set(a, state="acknowledged", owner_id=owner, owner_active_at=NOW - dt.timedelta(hours=9))

    async def release():
        async with session_scope("platform") as db:
            return await release_stalled(db)

    assert await _meanwhile(w, ids[-1], release()) == {"released": 5}
    assert _row(ids[-1], "owner_id") == owner  # its owner has just worked on it


async def test_an_alarm_taken_out_of_a_case_of_two(client):
    w = _world()
    first = _alarm(w, "Inbox rule", hours_ago=2, account="a.ferri")
    await _group()
    case_id = _row(first, "case_id")
    await sign_in(client, "admin@acme.test")
    r = await _meanwhile(w, first, client.post(f"/api/v1/cases/{case_id}/alarms/{w['alarm']}/detach",
                                               json={"version": _case(case_id, "version")}))
    assert r.status_code == 200 and r.json() == {"dissolved": True}, r.text


async def test_a_grouping_of_an_alarm_with_a_repetition(client):
    w = _world()
    first = _alarm(w, "Inbox rule", hours_ago=2, account="a.ferri")
    repetition = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    _set(repetition, duplicate_of=first, state="in_series")

    async def group():
        async with session_scope("platform") as db:
            out = await grouping.group(db, w["alarm"])
            await db.commit()
            return out

    out = await _meanwhile(w, repetition, group())
    assert out["case_id"] == _row(repetition, "case_id") == _row(first, "case_id")


async def test_an_import_that_updates_a_series_and_repeats_it(client):
    """The page updated an occurrence, then marked a new one, for which it locked the first of the series; the analyst
    who closed the series held the first and waited for the occurrence."""
    w = _world()
    await sign_in(client, "admin@acme.test")
    # The analyst locks in id order: the first of the series, then the occurrence that the import holds.
    first, repetition = sorted(_alarm(w, "Inbox rule", hours_ago=2, account="a.ferri") for _ in range(2))
    _set(repetition, duplicate_of=first, state="in_series", external_id="s-1")
    at = dt.datetime.now(dt.UTC)
    page = [NormalizedAlarm(external_id=f"s-{n}", title="Inbox rule", source_severity="High", source_created_at=at,
                            source_updated_at=at + dt.timedelta(minutes=1), first_event_at=at,
                            entities=[Entity(type="account", value="a.ferri")]) for n in (1, 2)]
    async with session_scope("tenant", w["tid"]) as db:
        k, out = await db.get(Connector, w["k"]), PageResult()
        await store_page(db, k, {}, page, await existing_for(db, k.id, ["s-1", "s-2"]), None, out)
        closing = asyncio.create_task(client.post(f"/api/v1/alarms/{first}/close", json={
            "outcome": "benign", "note": "Expected.", "version": _row(first, "version")}))
        await asyncio.wait([closing], timeout=0.7)
        assert (out.created, out.updated) == (1, 1)
        async with db.begin_nested():
            assert await duplicates.detect(db, k, out.created_ids) == 1
        await db.commit()
    r = await closing
    assert r.status_code == 200, r.text
    assert _row(out.created_ids[0], "state") == "closed"  # with its series


async def test_a_lock_not_given_in_time_is_not_a_database_that_is_down(client, monkeypatch):
    w = _world()
    await sign_in(client, "admin@acme.test")

    async def locked(db, *_args, **_kwargs):
        await db.execute(text("SET LOCAL lock_timeout = '100ms'"))
        await db.execute(text("UPDATE alarms SET title = title WHERE id = :id"), {"id": w["alarm"]})

    monkeypatch.setattr(alarms, "take", locked)
    with owner_conn() as c, c.transaction():
        c.execute("SELECT 1 FROM alarms WHERE id = %s FOR UPDATE", (w["alarm"],))
        r = await client.post(f"/api/v1/alarms/{w['alarm']}/take")
    assert (r.status_code, r.json()["error"]["code"]) == (503, "database_busy")


async def test_an_import_that_repeats_an_alarm_of_a_case(client):
    """The import held the alarm its new one may repeat, not its case, which the new one joins as well: who acted on the
    case held it and waited for the alarm."""
    w = _world()
    first = _alarm(w, "Inbox rule", hours_ago=2, account="a.ferri")
    await _group()
    case_id = _row(first, "case_id")
    await sign_in(client, "admin@acme.test")
    at = dt.datetime.now(dt.UTC)
    page = [NormalizedAlarm(external_id="s-1", title="Inbox rule", source_severity="High", source_created_at=at,
                            source_updated_at=at, first_event_at=at, entities=[Entity(type="account", value="a.ferri")])]
    async with session_scope("tenant", w["tid"]) as db:
        k, out = await db.get(Connector, w["k"]), PageResult()
        await store_page(db, k, {}, page, {}, None, out)
        taking_out = asyncio.create_task(client.post(f"/api/v1/cases/{case_id}/alarms/{w['alarm']}/detach",
                                                     json={"version": _case(case_id, "version")}))
        await asyncio.wait([taking_out], timeout=0.7)
        async with db.begin_nested():
            assert await duplicates.detect(db, k, out.created_ids) == 1
        await db.commit()
    r = await taking_out
    assert r.status_code == 200, r.text


async def test_an_import_holds_only_the_alarms_it_may_repeat(client):
    """Every open alarm of the same detection with a value in common was held until the page was stored, however old or
    many: an analyst who closed one waited for the import."""
    w = _world()
    await sign_in(client, "admin@acme.test")
    old = _alarm(w, "Inbox rule", hours_ago=24 * 30, account="a.ferri")
    shared = [_alarm(w, "Port scan", hours_ago=1, host="scanner-01", account=f"user{i}") for i in range(17)]  # not identical
    at = dt.datetime.now(dt.UTC)
    page = [NormalizedAlarm(external_id=f"s-{title}", title=title, source_severity="High", source_created_at=at,
                            source_updated_at=at, first_event_at=at, entities=[Entity(type=kind, value=value)])
            for title, kind, value in (("Inbox rule", "account", "a.ferri"), ("Port scan", "host", "scanner-01"))]
    async with session_scope("tenant", w["tid"]) as db:
        k, out = await db.get(Connector, w["k"]), PageResult()
        await store_page(db, k, {}, page, {}, None, out)
        for alarm in (old, shared[0]):
            r = await asyncio.wait_for(client.post(f"/api/v1/alarms/{alarm}/take", json={"version": _row(alarm, "version")}), 3)
            assert r.status_code == 200, r.text
        assert await duplicates.detect(db, k, out.created_ids) == 0
        await db.commit()
